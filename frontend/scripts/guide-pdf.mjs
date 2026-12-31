// El manual y la guía rápida de deportes en PDF, a partir de su Markdown
// (docs/deportes/). El texto se corrige en el .md y el PDF se vuelve a sacar. Quedan en
// frontend/public/guias, de donde los descarga el cliente (backend/app/core/guides.py):
//
//   npx playwright install chromium   (una sola vez)
//   node scripts/guide-pdf.mjs
//
// Las letras son las de la plataforma y se bajan de Google Fonts al generarlo.
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const dir = path.join(root, "docs", "deportes");
const outDir = path.join(root, "frontend", "public", "guias");
const logo = (await readFile(path.join(root, "frontend", "components", "brand", "logo-mark.png"))).toString("base64");

const text = (node) =>
  typeof node === "string" ? node : Array.isArray(node) ? node.map(text).join("") : (node?.props ? text(node.props.children) : "");
const slug = (s) =>
  s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

const components = {
  // Una imagen sola en su párrafo es una captura, con su pie.
  p: ({ node, children }) =>
    node.children.length === 1 && node.children[0].tagName === "img" ? children : h("p", null, children),
  img: ({ src, alt }) => h("figure", null, h("img", { src, alt }), h("figcaption", null, alt)),
  h2: ({ children }) => h("h2", { id: slug(text(children)) }, children),
};

const CSS = `
  @page { size: A4; }
  * { box-sizing: border-box; }
  html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  body { margin: 0; font: 400 10.6pt/1.5 Barlow, Arial, sans-serif; color: #1b2233; }
  h1, h2, h3 { font-family: "Barlow Condensed", "Arial Narrow", sans-serif; line-height: 1.1; color: #0a1120; break-after: avoid; }
  h2 { font-size: 25pt; font-weight: 600; margin: 0 0 5mm; padding-bottom: 2.5mm; border-bottom: 2.5pt solid #dda520; }
  section { display: flow-root; }
  h3 { font-size: 16pt; font-weight: 600; margin: 6mm 0 2mm; }
  p { margin: 0 0 3mm; orphans: 3; widows: 3; }
  ul, ol { margin: 0 0 3mm; padding-left: 5.5mm; }
  li { margin-bottom: 1.2mm; }
  li::marker { color: #a8791c; font-weight: 700; }
  a { color: #7a5510; }
  strong { font-weight: 700; color: #0a1120; }
  table { border-collapse: collapse; width: 100%; margin: 1mm 0 4mm; font-size: 9.8pt; line-height: 1.4; }
  thead { display: table-header-group; }
  tr { break-inside: avoid; }
  th { text-align: left; background: #0a1120; color: #fff; font-weight: 600; padding: 2mm 2.6mm; }
  td { padding: 2mm 2.6mm; border-bottom: .6pt solid #d9dce4; vertical-align: top; }
  blockquote { margin: 3mm 0 4mm; padding: 2.8mm 4mm; background: #fbf4e1; border-radius: 2mm; break-inside: avoid; overflow: hidden; }
  blockquote p { margin: 0; }
  figure { float: right; clear: right; margin: 0 0 4mm 7mm; break-inside: avoid; }
  figure img { display: block; width: 100%; border-radius: 2.5mm; border: .8pt solid #1e2a44; }
  figcaption { font-size: 8.4pt; color: #56607a; margin-top: 1.4mm; }
`;

const MANUAL = `
  .salto { break-after: page; }
  section:has(figure), section:has(table) { break-inside: avoid; }
  figure { width: 54mm; }
  .portada { height: 297mm; padding: 30mm 22mm; background: #0a1120; color: #fff; display: flex; flex-direction: column; page: portada; }
  @page portada { margin: 0; }
  .marca { display: flex; align-items: center; gap: 4mm; font-weight: 700; font-size: 20pt; }
  .marca img { width: 18mm; } .marca b { color: #dda520; font-weight: 700; }
  .portada h1 { color: #fff; font-size: 62pt; font-weight: 600; margin: auto 0 6mm; letter-spacing: -.01em; }
  .portada p { font-size: 14pt; color: #c9d0de; max-width: 130mm; }
  .portada small { margin-top: auto; } .portada small p { font-size: 9.5pt; color: #8d9ab4; }
  .indice { list-style: none; padding: 0; columns: 1; margin: 0 0 6mm; }
  .indice li { border-bottom: .6pt solid #d9dce4; margin: 0; padding: 2.1mm 0; font-size: 12pt; }
  .indice a { color: #0a1120; text-decoration: none; display: flex; justify-content: space-between; }
  .indice span { color: #7a5510; font-weight: 600; }
`;

const RAPIDA = `
  body { font-size: 10pt; line-height: 1.42; }
  .cabeza { background: #0a1120; color: #fff; border-radius: 3mm; padding: 5mm 7mm; display: flex; align-items: center; gap: 5mm; margin-bottom: 4mm; }
  .cabeza img { width: 14mm; } .cabeza h1 { color: #fff; font-size: 30pt; font-weight: 600; margin: 0; }
  h2 { font-size: 17pt; margin: 4.5mm 0 2mm; padding-bottom: 1mm; border-width: 1.5pt; }
  section { break-inside: avoid; }
  figure { width: 56mm; } figcaption { display: none; }
  p, ul, ol { margin-bottom: 2mm; } table { margin-bottom: 3mm; }
`;

function page(css, body) {
  return `<!doctype html><html lang="es"><head><meta charset="utf-8"><base href="${pathToFileURL(dir).href}/">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600&family=Barlow:ital,wght@0,400;0,600;0,700;1,400&display=block">
<style>${CSS}${css}</style></head><body>${body}</body></html>`;
}

const render = (md) => renderToStaticMarkup(h(Markdown, { remarkPlugins: [remarkGfm], components }, md));
// Cada capítulo empieza en página nueva.
const CUT = `<div class="salto"></div>`;
/** Cada apartado en su bloque: su captura no se mete en el siguiente ni se separa de su texto. */
const blocks = (md) =>
  md.split(/^(?=###? )/m).map((part) => `${part.startsWith("## ") ? CUT : ""}<section>${render(part)}</section>`).join("");
const mark = `<img src="data:image/png;base64,${logo}" alt="">`;

/** Separa el título, el resumen (hasta el primer `##`) y el resto. */
async function read(name) {
  const md = (await readFile(path.join(dir, name), "utf8")).replaceAll("\r\n", "\n");
  const [head, ...rest] = md.split(/^(?=## )/m);
  const [title, ...intro] = head.trim().split("\n");
  return { title: title.replace(/^# /, ""), intro: intro.join("\n").trim(), sections: rest };
}

const browser = await chromium.launch();
const tab = await browser.newPage();

async function pdf(html, out, title, margin) {
  // Un archivo, para que las rutas de las capturas se resuelvan desde docs/deportes.
  const tmp = path.join(dir, ".guia.html");
  await writeFile(tmp, html.replace("<style>", `<title>${title}</title><style>`));
  await tab.goto(pathToFileURL(tmp).href, { waitUntil: "networkidle" });
  await tab.evaluate(() => document.fonts.ready);
  const missing = await tab.evaluate(() => [...document.images].filter((i) => !i.naturalWidth).map((i) => i.src));
  if (missing.length) throw new Error(`Faltan capturas: ${missing.join(", ")}`);
  if (!(await tab.evaluate(() => document.fonts.check("16px Barlow")))) throw new Error("No se cargó la letra Barlow");
  const foot = `font:8pt Arial;color:#56607a;width:100%;padding:0 18mm;display:flex;justify-content:space-between`;
  const buffer = await tab.pdf({
    path: out, format: "A4", printBackground: true, preferCSSPageSize: true, tagged: true,
    displayHeaderFooter: true, headerTemplate: "<span></span>", margin,
    footerTemplate: `<div style="${foot}"><span>Sebasanálisis · ${title}</span><span class="pageNumber"></span></div>`,
  });
  return buffer;
}

try {
  const manual = await read("manual-de-deportes.md");
  const [lead, note] = manual.intro.split(/\n\n(?=> )/);
  const titles = manual.sections.map((s) => s.split("\n")[0].replace(/^## /, ""));
  const body = (pages) => page(MANUAL,
    `<section class="portada"><div class="marca">${mark}<span>Sebas<b>análisis</b></span></div>
<h1>${manual.title}</h1>${render(lead)}<small>${render(note.replace(/^> /gm, ""))}</small></section>
<section><h2>Contenido</h2><ol class="indice">${titles.map((t, i) => `<li><a href="#${slug(t)}">${t}<span>${pages[i] ?? ""}</span></a></li>`).join("")}</ol></section>
${blocks(manual.sections.join(""))}`);
  const margin = { top: "18mm", bottom: "18mm", left: "18mm", right: "18mm" };
  const out = path.join(outDir, "manual-de-deportes.pdf");
  // Dos pasadas: la primera dice en qué página cae cada capítulo.
  const first = (await pdf(body([]), out, manual.title, margin)).toString("latin1");
  await pdf(body(chapterPages(first, titles)), out, manual.title, margin);

  const quick = await read("guia-rapida.md");
  await pdf(page(RAPIDA, `<header class="cabeza">${mark}<h1>${quick.title}</h1></header>${render(quick.intro)}${blocks(quick.sections.join("")).replaceAll(CUT, "")}`),
    path.join(outDir, "guia-rapida.pdf"), quick.title, { top: "12mm", bottom: "15mm", left: "15mm", right: "15mm" });
} finally {
  await browser.close();
  await import("node:fs/promises").then((fs) => fs.rm(path.join(dir, ".guia.html"), { force: true }));
}

/** La página de cada capítulo, por los destinos con nombre que deja Chromium. */
function chapterPages(raw, titles) {
  const objects = new Map([...raw.matchAll(/(?:^|\n)(\d+) 0 obj\n([\s\S]*?)\nendobj/g)].map((m) => [m[1], m[2]]));
  const kids = [];
  const walk = (id) => {
    const o = objects.get(id) ?? "";
    if (/\/Type \/Pages/.test(o)) for (const k of (o.match(/\/Kids \[([^\]]*)\]/)?.[1] ?? "").matchAll(/(\d+) 0 R/g)) walk(k[1]);
    else kids.push(id);
  };
  const top = [...objects].find(([, o]) => /\/Type \/Catalog/.test(o))?.[1].match(/\/Pages (\d+) 0 R/)?.[1];
  walk(top);
  return titles.map((t) => {
    const at = raw.match(new RegExp(`/${slug(t)} \\[(\\d+) 0 R`))?.[1];
    if (!at) throw new Error(`Sin página para "${t}"`);
    return kids.indexOf(at) + 1;
  });
}
