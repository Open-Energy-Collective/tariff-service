// Added to the documentation page, after the viewer. It reads the `ui` the viewer's script sets.
// Model links: [Rate](#model-Rate) opens and shows that model. The viewer has no anchors for models.
document.addEventListener("click", (event) => {
  const link = event.target.closest && event.target.closest('a[href*="#model-"]');
  if (!link) return;
  event.preventDefault();
  const name = link.getAttribute("href").split("#model-")[1];
  const show = (tries) => {
    const title = [...document.querySelectorAll(".models article .json-schema-2020-12__title")]
      .find((found) => found.textContent.trim() === name);
    if (!title) {
      const section = document.querySelector(".models:not(.is-open) button.models-control");
      if (section && tries) { section.click(); setTimeout(() => show(tries - 1), 100); }
      return;
    }
    const button = title.closest("button");
    if (button && button.getAttribute("aria-expanded") === "false") button.click();
    title.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  show(5);
});
// A heading above the first model of each `x-group`, and a label on every enum.
// Attributes and CSS, not new elements, so the viewer's own redraws are not disturbed.
const style = document.createElement("style");
style.textContent = `
  .swagger-ui .opblock-tag[data-tag="default"] { display: none; }
  .swagger-ui .models article.json-schema-2020-12[data-group] { position: relative;
    margin-top: 64px; overflow: visible; }
  .swagger-ui .models article[data-group] > .json-schema-2020-12-body { overflow-x: auto; }
  .models article[data-group]::before { content: attr(data-group); position: absolute;
    top: -36px; left: 0; font: 600 18px sans-serif; color: #3b4151; }
  .models article[data-enum] > .json-schema-2020-12-head .json-schema-2020-12__title::after {
    content: "enum"; margin-left: 8px; padding: 1px 6px; border-radius: 3px;
    font: 600 11px sans-serif; color: #fff; background: #6b7280; }
  .models article[data-composed] > .json-schema-2020-12-head > .json-schema-2020-12__attribute--primary {
    font-size: 0; }
  .models article[data-composed] > .json-schema-2020-12-head > .json-schema-2020-12__attribute--primary::after {
    content: "object"; font-size: 12px; }`;
document.head.append(style);
const label = () => {
  const schemas = ui.specSelectors.specJson().toJS().components?.schemas ?? {};
  let last;
  for (const article of document.querySelectorAll('.models article[data-json-schema-level="0"]')) {
    const name = article.querySelector(".json-schema-2020-12__title")?.textContent.trim();
    const schema = schemas[name];
    if (!schema) continue;
    if (schema.enum) article.dataset.enum = "";
    if (schema.allOf) article.dataset.composed = "";  // Else shown as "(any & object)".
    if (schema["x-group"] !== last) article.dataset.group = last = schema["x-group"];
  }
};
new MutationObserver(label).observe(document.querySelector("#swagger-ui"), { childList: true, subtree: true });
label();  // The page may already be drawn, and then nothing changes for the observer to see.
