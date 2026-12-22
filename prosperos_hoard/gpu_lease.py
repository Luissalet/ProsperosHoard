"""The family hub's GPU lease for Prospero's GPU jobs, on top of its own VRAM gate (`engine.check_vram_or_wait`).

While a GPU-lane job runs, the hub knows it holds the card, so the language models, the editor's transcription and the image engine
queue behind one another instead of loading at the same moment. The lease is a hint with a fallback: with no hub the library checks the
card locally and lets the job go. An invalid Hub request stops the job so it cannot use another card. `PROSPERO_GPU_LEASE=0` (also `off`, `false`, `no`) turns it off
completely and the job runs exactly as before. When the hub keeps the lease queued past `WAIT_S`, the job goes to `waiting_gpu`
(its own retry loop, up to 30 minutes) instead of blocking the worker.

Pure logic: no FastAPI here. `hold(job, vram_estimates)` is a context manager; `lease_fn` is injectable so tests never need a hub.
"""

from __future__ import annotations

import contextlib
import logging
import os
from typing import Any, Callable, Iterator, Optional

from .hoard_link import LeaseTimeout, lease as family_lease
from .hoard_link.lease import Lease, LeaseError
from .jobs import WaitingForResources

log = logging.getLogger("prosperos_hoard.gpu_lease")

ENV = "PROSPERO_GPU_LEASE"
OWNER = "prospero"
WAIT_S = 120.0
DEFAULT_MB = 7000
#: job type -> the VRAM class it needs (an image job's class comes from its engine)
TYPE_CLASS = {"clip_upscale": "esrgan", "animate": "wan", "compose_song": "ace", "character_sheet": "qwen21", "edit_image": "qwen21"}
#: an edit's class comes from its operation (an upscale is not a 12 GB edit model)
EDIT_CLASS = {"upscale": "esrgan", "remove_background": "birefnet", "pose_map": "control", "depth_map": "control"}
#: a generate job with a clip template needs the video model, not the image engine
TEMPLATE_CLASS = {"wan22_ti2v": "wan", "wan22_i2v_14b": "wan14b", "wan22_flf2v": "wan14b", "auto_clip": "wan14b",
                  "wan21_infinitetalk": "wan14b", "wan22_s2v": "wan_s2v", "auto_sing": "wan_s2v",
                  "wan_animate2": "wan_animate", "ace15_song": "ace",
                  "ltx23_i2v": "wan14b", "ltx23_i2v_hq": "wan14b", "ltx23_control": "wan14b"}


def enabled() -> bool:
    return os.environ.get(ENV, "1").strip().lower() not in ("0", "off", "false", "no")


def vram_class(job: dict[str, Any], resolve_image_engine: Optional[Callable[[], str]] = None,
               resolve_template_class: Optional[Callable[[str], Optional[str]]] = None) -> str:
    params = job.get("params") or {}
    if job["type"] == "generate_image" and params.get("template") == "flashhead_lite":
        return "flashhead_lite"
    if job["type"] in ("retake", "clip_edit"):
        return "wan14b" if params.get("quality") == "final" else "wan"
    if job["type"] == "edit_image" and params.get("operation") in EDIT_CLASS:
        return EDIT_CLASS[params["operation"]]
    if job["type"] == "generate_image" and params.get("template"):
        if resolve_template_class:
            try:
                declared = resolve_template_class(params["template"])
                if declared:
                    return declared
            except Exception:  # no usable spec: retain the existing model-family fallback
                pass
        if params["template"] in TEMPLATE_CLASS:
            return TEMPLATE_CLASS[params["template"]]
    if job["type"] == "generate_image":
        picked = str(params.get("engine") or "auto")
        if picked != "auto":
            return picked
        try:
            return resolve_image_engine() if resolve_image_engine else "sdxl"
        except Exception:  # noqa: BLE001 - no answer from ComfyUI: the default class
            return "sdxl"
    return TYPE_CLASS.get(job["type"], "sdxl")


def estimate_mb(job: dict[str, Any], vram_estimates: dict[str, int], resolve_image_engine: Optional[Callable[[], str]] = None,
                resolve_template_class: Optional[Callable[[str], Optional[str]]] = None) -> int:
    return int(vram_estimates.get(vram_class(job, resolve_image_engine, resolve_template_class), DEFAULT_MB))


def _purpose(job: dict[str, Any]) -> str:
    return f"{job['type']} {job['id']}"[:80]


class RenderLease(Lease):
    def __init__(self, service: str, **options: Any):
        super().__init__(**options)
        self.service = service

    def _body(self) -> dict[str, Any]:
        return {**super()._body(), "service": self.service}


def default_lease(*, service: Optional[str] = None, **options: Any) -> Lease:
    return RenderLease(service, **options) if service else family_lease(**options)


@contextlib.contextmanager
def hold(job: dict[str, Any], vram_estimates: Callable[[], dict[str, int]], *, lease_fn: Optional[Callable[..., Any]] = None,
         resolve_image_engine: Optional[Callable[[], str]] = None, on_gpu: Optional[Callable[[str, Optional[int]], None]] = None,
         gpu: Optional[int] = None, resident_mb: int = 0, resolve_template_class: Optional[Callable[[str], Optional[str]]] = None,
         service: Optional[str] = None) -> Iterator[Any]:
    """Hold the hub's lease while the body runs (nothing when it is off or cannot be had). ``on_gpu(job_id, gpu)`` hears which card."""
    if not enabled():
        yield None
        return
    lease_cm: Any = None
    try:
        estimate = estimate_mb(job, vram_estimates(), resolve_image_engine, resolve_template_class)
        # The driver's device total already includes this worker's resident memory.
        mb = max(min(estimate, 1024), estimate - max(0, resident_mb))
        options = dict(vram_mb=mb, purpose=_purpose(job), owner=OWNER, timeout_s=WAIT_S)
        if gpu is not None:
            options["gpu"] = gpu
        if service:
            options["service"] = service
        lease_cm = (lease_fn or default_lease)(**options)
        lease_cm.__enter__()
    except WaitingForResources:
        raise
    except Exception as error:  # noqa: BLE001
        lease_cm = None
        if isinstance(error, LeaseError) and not isinstance(error, LeaseTimeout):
            raise
        if isinstance(error, LeaseTimeout):
            raise WaitingForResources(f"waiting for the family hub's GPU lease ({error}); retrying every 15 s for up to 30 min.") from error
        log.info("no GPU lease for job %s (%s); it runs under its own VRAM gate", job.get("id"), error)
    if lease_cm is not None and on_gpu is not None:
        try:
            on_gpu(job["id"], getattr(lease_cm, "gpu", None))
        except Exception:  # noqa: BLE001
            pass
    try:
        yield lease_cm
    finally:
        if lease_cm is not None:
            try:
                lease_cm.__exit__(None, None, None)
            except Exception:  # noqa: BLE001
                log.debug("releasing the GPU lease failed", exc_info=True)
