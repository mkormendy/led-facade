const wikiMenu = document.getElementById("wiki-menu");
const wikiToggle = document.querySelector(".wiki-menu-toggle");
const narrowWiki = window.matchMedia("(max-width: 700px)");
const wikiPages = document.querySelector("[data-wiki-pages]");
const wikiContent = document.getElementById("wiki-main");

document.querySelector(".wiki-skip").addEventListener("click", event => {
  event.preventDefault();
  wikiContent.focus();
});

function setWikiMenu(expanded) {
  wikiToggle.setAttribute("aria-expanded", String(expanded));
}

wikiToggle.hidden = false;
setWikiMenu(!narrowWiki.matches);
wikiToggle.addEventListener("click", () => {
  setWikiMenu(wikiToggle.getAttribute("aria-expanded") !== "true");
});
narrowWiki.addEventListener("change", event => setWikiMenu(!event.matches));

if (wikiPages) {
  const sections = [...wikiPages.querySelectorAll(":scope > section[id]")];
  const menuLinks = [...wikiMenu.querySelectorAll('a[href^="#"]')];
  let current = "";

  function showWikiPage(moveFocus) {
    const requested = location.hash.slice(1);
    if (requested === "wiki-main" && current) return;
    const page = sections.find(section => section.id === requested) ?? sections[0];
    const changed = page.id !== current;
    current = page.id;
    document.title = page.querySelector("h2").textContent + " · Stone façade LED matrix";

    sections.forEach(section => { section.hidden = section !== page; });
    menuLinks.forEach(link => {
      if (link.hash === "#" + current) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });

    if (changed && moveFocus) {
      wikiPages.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
  }

  wikiMenu.addEventListener("click", event => {
    const link = event.target.closest('a[href^="#"]');
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (narrowWiki.matches) setWikiMenu(false);
    if (link.hash === location.hash) wikiPages.focus();
  });

  window.addEventListener("hashchange", () => showWikiPage(true));
  showWikiPage(false);
}
