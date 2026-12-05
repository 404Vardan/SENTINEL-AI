# SENTINEL /// Brand

The look is an **instrument printed on paper**: warm paper, black ink, one alarm red, and sharp corners. The same tokens are used in the web UI (`web/app/globals.css`), the README banner, the social preview and these docs.

| Asset | File | Use |
|---|---|---|
| Mark | [`logo.svg`](logo.svg) | Favicon (`web/app/icon.svg`), avatars, small spaces |
| Banner | [`banner.png`](banner.png) | Top of the README |
| Social preview | [`social-preview.png`](social-preview.png) | GitHub social preview, at exactly 1280 × 640 |

The PNGs are rendered from the HTML sources in [`src/`](src). To regenerate them, run `node docs/brand/src/render.mjs` (this needs Playwright and `web/node_modules` for the fonts).

## Name

- Write it **SENTINEL**, in capitals. In the display face, follow it with three red slashes: `SENTINEL ///`.
- In running text, "SENTINEL" or "SENTINEL AI" is fine.
- The tagline is **"The LLM selects. Code verifies."**

## Colour

| Token | Hex | Use |
|---|---|---|
| paper | `#e8e3d6` | Page background |
| sheet | `#f1ede3` | Raised surfaces |
| ink | `#111110` | Text and the mark's ground |
| dim | `#5e584d` | Secondary text and labels |
| rule | `#c9c2b2` | Hairlines |
| red | `#ff3b1f` | Failure, origin and destructive marks; the `///` (never for body text) |
| red-ink | `#b3200a` | Red text on paper |
| amber / amber-ink | `#ffb000` / `#8a5a00` | Warnings |
| ok | `#17613c` | Verified and grounded **only** |

## Type

| Role | Face |
|---|---|
| Display | **Anton**, uppercase, tight leading |
| Everything else | **IBM Plex Mono** 400/500; labels are uppercase with wide tracking |

## Visual language

- Sharp corners and 1 px hairlines.
- `§NN` section codes.
- A faint paper grain.
- Black-and-red hazard stripes, used only as an edge.
- Numbers shown in brand assets must come from real runs, as in the social preview.
