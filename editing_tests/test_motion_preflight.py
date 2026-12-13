"""Pre-export checks on pinned revisions and real seek-driven browser effects."""
from io import BytesIO
import importlib.util

from PIL import Image
import pytest
from pydantic import ValidationError

from conftest import make_services
from prosperos_hoard.editing.agent_tools import call_tool
from prosperos_hoard.editing.html_motion import HtmlMotion, browser_executable
from prosperos_hoard.editing.html_motion_args import MotionPreflightArgs
from prosperos_hoard.editing.motion_preflight import _overshoots, _issues

BROWSER = pytest.mark.skipif(importlib.util.find_spec("playwright") is None or not browser_executable(),
                             reason="optional browser runtime not installed")
PAGE = """<!doctype html><style>
body{margin:0;font:20px Arial;overflow:hidden}
#tag{position:absolute;top:15px;white-space:nowrap}
#bar{position:absolute;top:80px;width:30px;height:20px;background:red}
#other{animation:move 3s cubic-bezier(.5,0,.5,2) both paused}
@keyframes move {to{transform:translateX(10px)}}
</style><div id="tag">Title</div><div id="bar"></div><div id="other"></div>
<script>
const motion=bar.animate([{transform:'translateX(0px)'},{transform:'translateX(200px)'}],{duration:2000,fill:'both'});
motion.pause();
window.seek=t=>{
  tag.style.left=(t<.5?-5:t<1?2:60)+'px';
  for(const a of document.getAnimations()) a.currentTime=t*1000;
};
</script>"""


def test_curve_extrema_and_margin_bounds():
    assert _overshoots("cubic-bezier(0.1, -0.5, 0.3, 1)")
    assert _overshoots("cubic-bezier(0, 0, 0.5, 1.5)")
    assert not _overshoots("cubic-bezier(0, 1.1, 0.2, 0.5)")
    assert not _overshoots("ease-out")
    for n in (-1, 26, float("nan")):
        with pytest.raises(ValidationError):
            MotionPreflightArgs(composition="a" * 32, margin_pct=n)


def test_effect_clocks_and_missing_coverage():
    effect = dict(target="h1", name="fade", first=0, last=.9, delay=130, duration=5,
                  running=False, clock=True, end=135, curves=["linear"])
    data = dict(frames=[[], []], effects=[effect, dict(effect, end=float("inf")),
                                        dict(effect, running=True), dict(effect, clock=False)])
    issues = list(_issues(data, [0, .9], 1, 10, 5))
    assert [i["rule"] for i in issues] == ["time.subframe", "time.running"]


def test_separate_intervals_and_ignore_hidden_text():
    box = dict(id="label", text="Hello", x0=-2, x1=90, y0=12, y1=45, opacity=1, frac=1)
    data = dict(width=120, height=60, effects=[],
                frames=[[box], [box], [dict(box, opacity=0)], [box], [dict(box, x1=-1)]])
    issues = list(_issues(data, [0, .1, .2, .3, .4], .5, 10, 0))
    assert [(i["at_s"], i["until_s"]) for i in issues] == [(0, .1), (.3, .3)]


@BROWSER
def test_saved_revision_uses_export_times_and_preserves_paused_frame(tmp_path):
    svc = make_services(tmp_path)
    try:
        store = HtmlMotion(svc.config.data_dir)
        meta = dict(name="Browser", width=320, height=180, fps=10, duration=2)
        cid = store.save(html=PAGE, **meta)["id"]
        store.save(composition=cid, expected_revision=1, html="<script>window.seek=t=>{}</script>", **meta)
        report = call_tool(svc, "motion_preflight", {"composition": cid, "revision": 1})
        assert report["frames"] == report["sampled"] == 20
        assert report["revision"] == 1 and not report["partial"]
        assert report["timed"] == 2
        by_rule = {i["rule"]: i for i in report["issues"]}
        assert by_rule["text.clipped"]["until_s"] == .4
        assert by_rule["text.margin"]["at_s"] == .5
        assert by_rule["time.overrun"]["at_s"] == 1.9
        assert by_rule["time.overrun"]["end_s"] == 3
        assert by_rule["curve.overshoot"]["target"] == "#other"
        still, _ = store.frame(cid, 1, 1)
        assert Image.open(BytesIO(still)).getpixel((115, 90))[:3] == (255, 0, 0)
        empty = call_tool(svc, "motion_preflight", {"composition": cid})
        assert empty["partial"] and empty["issue_count"] == 0 and empty["revision"] == 2
    finally:
        svc.stop()
