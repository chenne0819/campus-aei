// Locally bundled Tabler icons. Text labels remain the accessible name.
const NS = "http://www.w3.org/2000/svg";
export function icon(name, extraClass = "") {
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "icon " + extraClass);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const use = document.createElementNS(NS, "use");
  use.setAttribute("href", "/assets/icons.svg#" + name);
  svg.append(use);
  return svg;
}
export function decorateNavigation() {
  const views = {
    food: "tools-kitchen-2",
    places: "building-store",
    bookings: "ticket",
    guide: "info-circle",
    provider: "briefcase",
  };
  const work = {
    batches: "package",
    collections: "clipboard-check",
    publish: "plus",
    outcomes: "recycle",
  };
  document
    .querySelectorAll("[data-view]")
    .forEach((button) => button.prepend(icon(views[button.dataset.view])));
  document
    .querySelectorAll("[data-work]")
    .forEach((button) => button.prepend(icon(work[button.dataset.work])));
  document
    .querySelectorAll("[data-icon]")
    .forEach((node) => node.replaceChildren(icon(node.dataset.icon)));
}
