import words from "./locale_en.js";

// Preserve text, paths and user content while translating generated layer names.
export function exportRecipe(recipe) {
  if (!english || !recipe) return recipe;
  const faces = { ...recipe.faces };
  for (const [side, face] of Object.entries(faces)) {
    faces[side] = { ...face, items: face.items.map(item => {
      if (item.type === "text") return item;
      return { ...item, label: item.type === "icon" || item.type === "qr" ? uiText(item.label) : item.label,
        layersRaw: item.layersRaw?.map(layer => ({ ...layer, label: uiText(layer.label) })) };
    }) };
  }
  return { ...recipe, language: "en", faces };
}

const button = globalThis.document?.querySelector("#languageToggle");
const attrs = ["title", "aria-label", "placeholder", "alt"];
const originals = new WeakMap();
let english = false;

export function uiText(value) {
  if (!english || !value || !/[一-鿿]/.test(value)) return value;
  return value.replace(/[一-鿿]+/g, (key, index) => {
    const label = words[key] || key.match(/./gu).map(c => words[c]).filter(Boolean).join(" ") || "Custom";
    return (/[a-z0-9]/i.test(value[index-1] || "") ? " " : "") + label +
      (/[a-z0-9]/i.test(value[index+key.length] || "") ? " " : "");
  }).replaceAll("，", ", ").replaceAll("。", ". ").replaceAll("：", ": ")
    .replaceAll("（", " (").replaceAll("）", ")").replaceAll("、", ", ").replaceAll("？", "?").replaceAll("「", "“").replaceAll("」", "”");
}

function localize(node, attr) {
  const value = attr ? node.getAttribute(attr) : node.data;
  if (!value) return;
  const saved = originals.get(node) || {};
  const prev = saved[attr];
  const source = prev?.output === value ? prev.source : value;
  if (!/[一-鿿]/.test(source)) return;
  const output = uiText(source);
  saved[attr] = { source, output };
  originals.set(node, saved);
  if (output !== value) {
    if (attr) node.setAttribute(attr, output);
    else node.data = output;
  }
}

function visit(node) {
  if (node.nodeType === 3) {
    if (!node.parentElement?.closest("textarea,script,style,[translate=no],[contenteditable=true]")) localize(node);
  } else if (node.nodeType === 1 && !node.matches("script,style,textarea,[translate=no]")) {
    for (const attr of attrs) if (node.hasAttribute(attr)) localize(node, attr);
    if (node.matches("option:not([value])")) node.value = node.textContent;
    node.childNodes.forEach(visit);
  }
}

const observer = new MutationObserver(records => {
  for (const r of records) {
    if (r.type === "childList") r.addedNodes.forEach(visit);
    else if (r.type === "attributes") localize(r.target, r.attributeName);
    else visit(r.target);
  }
});
function setEnglish(on) {
  observer.disconnect();
  english = on;
  document.documentElement.lang = on ? "en" : "zh-CN";
  button.textContent = on ? "ZH" : "EN";
  button.title = on ? "Switch to Chinese" : "切换至英文";
  const motif = document.querySelector("#motifNameInput");
  if (motif && motif.value === motif.defaultValue) motif.value = motif.defaultValue = on ? "My motif" : "我的花样";
  visit(document.documentElement);
  if (on) observer.observe(document.documentElement, {
    subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: attrs
  });
}
if (button) {
  try { setEnglish(localStorage.getItem("chip.language") === "en"); } catch { setEnglish(false); }
  button.onclick = () => {
    setEnglish(!english);
    try { localStorage.setItem("chip.language", document.documentElement.lang); } catch {}
  };
}
