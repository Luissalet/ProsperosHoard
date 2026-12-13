import test from "node:test";
import assert from "node:assert/strict";
import { upscaleProfiles, upscaleSelection } from "../src/upscale.ts";

test("edit nodes only show presets that match the model and the actual scale", () => {
  const [text, web] = upscaleProfiles;
  assert.equal(upscaleSelection(null, undefined).value, "x2");
  assert.equal(upscaleSelection(null, 4).value, "x4");
  assert.equal(upscaleSelection(text.model, 2).value, text.model);
  assert.equal(upscaleSelection(web.model, "4").value, web.model);
  assert.deepEqual(upscaleSelection(text.model, 4), { value: "custom", caption: `×4 · ${text.model}` });
  assert.deepEqual(upscaleSelection(web.model, undefined), { value: "custom", caption: `×2 · ${web.model}` });
  assert.equal(upscaleSelection("other.pth", 4).caption, "×4 · other.pth");
});
