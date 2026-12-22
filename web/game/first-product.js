// Claude-written (22 Dec 2026). The set-up quarter's choice of first product. Every later product is launched (research.js).
import { R } from "./ui.js";

export function firstProductPicker(v, chosen) {
  if (!v.first_set_up) return "";
  return `<fieldset class="card" id="first-product"><legend><b>Your first product</b></legend>
    ${v.first_products.map((p) => `<label class="inline" style="display:flex;gap:.5rem;align-items:flex-start;margin:.35rem 0">
      <input type="radio" name="first-product" value="${p.code}" ${p.code === chosen ? "checked" : ""}> <span><b>${p.name}</b> <span class="note">${p.what}</span></span></label>`).join("")}
    <p class="note">It sells from the first quarter. Every other product has to be launched later, which takes actuaries, a fee of ${R(1.5e6)} or more and the regulator's approval. Choosing here redraws the page, so choose first.</p></fieldset>`;
}
