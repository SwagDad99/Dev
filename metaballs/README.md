# Metaballs

An animated black-and-white "metaball" background: blobs that drift, merge into one another and pull apart again. It runs on the GPU (WebGL 2), so it stays smooth at full screen.

Open `index.html` in a browser to play with it. A settings panel lets you tune the effect (press **H** to hide or show it).

## Controls

| Control | What it does |
| --- | --- |
| Bubbles | How many blobs (2–32) |
| Size | How big they are |
| Speed | How fast they move (0 freezes them) |
| Gravity | Centre: they float. Left: they fall. Right: they rise. Farther from centre pulls harder. Double-click to reset. |
| Softness | From crisp edges to a soft glow |
| Style | Solid, Outline, or Contours (solid blobs with rings around them) |
| Rings | Number of contour rings, 1–12 (Contours style only, default 4) |
| Hollow | Contours style only: drops the solid fill, so the blob's edge becomes a line and rings continue inside it too |
| Invert | Black blobs on white |
| Follow cursor | Adds a blob that follows the mouse |
| Shuffle | New random arrangement |
| Copy code | Copies a paste-ready background with the current settings |

## Using it as a background on your own page

Click **Copy code** and paste the result just before `</body>`. It adds a full-screen `<canvas>` behind your content (`z-index: -1`) and one `<script>` that contains the whole effect, with no libraries needed.

## How it works

Each blob gives off a field that is strongest at its centre and fades with distance (`radius² / distance²`). A shader adds up every blob's field at each pixel and paints it white where the total passes 1. Where two blobs come close, their fields add up in the gap and form the bridge that stretches and snaps as they part.

Gravity gives each blob its own weight, so blobs move at slightly different speeds and keep catching up with each other, merging and splitting. A blob that leaves one edge comes back from the other.
