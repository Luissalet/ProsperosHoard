export const upscaleProfiles = [
  { label: "upscaleText", model: "2x_Text2HD_v.1-RealPLKSR.pth", scale: 2 },
  { label: "upscaleWeb", model: "4xNomosWebPhoto_RealPLKSR.safetensors", scale: 4 },
] as const;

// A node created via the API can pair an installed file with either output scale.
export function upscaleSelection(model: unknown, scale: unknown) {
  const factor = String(scale) === "4" ? 4 : 2;
  if (typeof model !== "string" || !model) return { value: `x${factor}` };
  const preset = upscaleProfiles.find(p => p.model === model && p.scale === factor);
  return preset ? { value: preset.model } : { value: "custom", caption: `×${factor} · ${model}` };
}
