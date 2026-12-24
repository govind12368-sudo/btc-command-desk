import { useEffect } from "react";

// What a search engine reads about a public page: its title, its description and its own address. The addresses are set here only (not in index.html),
// because index.html is served for every address and would call every page a copy of the front page (24 Dec 2026).
const SITE = "https://mybtcpartner.in";
const tag = (sel, make) => { let el = document.head.querySelector(sel); if (!el) { el = make(); document.head.appendChild(el); } return el; };

export function usePageMeta(title, description, path) {
  useEffect(() => {
    const oldTitle = document.title, d = tag('meta[name="description"]', () => Object.assign(document.createElement("meta"), { name: "description" })), old = d.content;
    const c = tag('link[rel="canonical"]', () => Object.assign(document.createElement("link"), { rel: "canonical" }));
    document.title = title; d.content = description; c.href = SITE + path;
    return () => { document.title = oldTitle; d.content = old; c.remove(); };
  }, [title, description, path]);
}
