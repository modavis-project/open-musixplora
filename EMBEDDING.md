# Embedded relationship graphs

Copy a standalone graph into a blog post, an online exhibition or a research guide. The builder lets you choose an example, an interface language and a starting view. It previews how the embed fits in an article or narrow column and generates an HTML iframe with a link to the standalone view. [Graph builder](https://modavis-project.github.io/open-musixplora/embeds/) · [Publisher guide in English and German](https://modavis-project.github.io/open-musixplora/embeds/guide.html)

## URLs and views

Open **Explore relationships** at the top of an entity page, or start in the relationship explorer and choose two records to compare. **Copy iframe** copies the current edition, selection and filters. **Embed settings** also sets the interface language, starting view, spacing and frame height, and provides HTML for manual copying. Paste the iframe and accompanying fallback link into the publisher's HTML editor.

Explorer embeds use the versioned Portable graph, for example [Symphonion Rococo, Data Edition 1](https://modavis-project.github.io/open-musixplora/version/1/graph-en.html?focus=4015584&embed=1). The same path without `embed=1` opens the full explorer. `focus` and optional `target` are exact original IDs. Use URL encoding for spaces and other special characters. `links=catalogue` includes untyped references, `direction=forward` or `direction=reverse` restricts the direction from the start record, and `family=Object` (for example) restricts the kinds of neighbors. `offset` selects a page of results. Set `view=graph` or `view=list` to choose a starting view, or omit it to adapt to the available width and graph size. Use `compact=1` for tighter spacing.

The public entry point is `https://modavis-project.github.io/open-musixplora/embeds/widget/graph.html`. This path and its existing presets address **Data Edition 1**. Give a materially changed data selection a distinct identifier or path and preserve the existing one so published embeds keep their data edition and selection. Local staging and independent static hosts can use the same paths relative to their Portable publication root.

| Parameter | Values and purpose |
| --- | --- |
| `graph` | `kinoorgel` and `busoni` select the provided graphs. |
| `lang` | `en` or `de` sets the interface and the language of linked records. Original names and source identifiers retain their catalogue spellings. |
| `view` | Omit for a width-adaptive start, or use `graph` or `list`. Readers can change the view inside the widget. |

A narrow embed starts with a reflowing list in adaptive mode. Hover and focus reveal an entity preview. The details button also supports touch, and the entity name opens the versioned record in a new tab. From a focused entity, Down Arrow enters the preview and Escape closes it. A pointer-only hover can leave keyboard focus in the surrounding page. The preview can still be dismissed by moving the pointer away or using its close control.

## Host requirements

Use the HTML from the builder. Keep the descriptive iframe title and the standalone hyperlink for editors that remove embedded content. For example, WordPress.com documents which plans allow custom iframes. A site with CSP may need to add the widget origin, `https://modavis-project.github.io`, to its existing `frame-src` policy. A site that disallows inline styles can set the iframe width to 100% in an approved stylesheet and keep the HTML height attribute. [WordPress.com code restrictions](https://wordpress.com/support/code/) · [Content Security Policy](https://www.w3.org/TR/CSP3/#directive-frame-src)

The sandbox permits scripts and independent popup tabs using `allow-scripts allow-popups allow-popups-to-escape-sandbox`. The iframe has an opaque origin because the sandbox omits `allow-same-origin`. Anchors to records and evidence use `noopener noreferrer`. The iframe sets `referrerpolicy="no-referrer"`. Both embed types run from static files without a parent script or live API. The presets load a small standalone bundle. Explorer embeds load the edition topology, discovery cards and requested archive blocks from Portable. An independent host must allow anonymous cross-origin GET requests for the modules and data, for example with `Access-Control-Allow-Origin: *`. Use HTTPS so the embedded viewer can verify the archive data with Web Crypto. [HTML iframe specification](https://html.spec.whatwg.org/multipage/iframe-embed-object.html#the-iframe-element)

A separate mirror should keep the widget embeddable over HTTPS and inspect its response’s `frame-ancestors` and `X-Frame-Options` headers if a publisher cannot frame it. The CSP of the main catalogue is independent of the static widget. [CSP response-side framing controls](https://www.w3.org/TR/CSP3/#directive-frame-ancestors)

## Data and maintenance

The shipped graphs are curated selections. Each contains six assertions and the seven corresponding catalogue entities. The browser does not download the full catalogue. The archived subject and object determine edge direction. Labels prefer a specific recorded role, then the relationship category or source wording. The illustrated manufacture link uses the classification of the linked event, with separate evidence for that classification and the underlying untyped link. Dashed lines indicate that the source leaves the relationship type unspecified. Preview facts, counts and evidence links come from the verified archival records. [Source documentation](embeds/DATA-SOURCES.md) · [Checksums and exact JSON paths](embeds/widget/source-manifest.json)

Cite the data with version DOI `10.5281/zenodo.24567547`. Add the original identifier when citing one object or person. The software is available under Apache 2.0. The edition inventory identifies the rights and attribution of its components. [Data edition](https://doi.org/10.5281/zenodo.24567547) · [Rights and citation](RIGHTS.md)

To inspect the small embed interface on its own, run the following command from the repository root and open its local address. [Local graph builder](http://127.0.0.1:5548/embeds/)

```sh
python3 -m http.server --bind 127.0.0.1 --directory . 5548
```

For a complete Portable preview and deployment use the regular staging workflow. It carries the graph builder and embedding guide under `embeds/` alongside the original edition views. Preview at the intended project prefix before publishing on a new host. [Portable staging and deployment](GITHUB_PAGES.md)
