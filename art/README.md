# Game artwork

The current **Tallinna lood** edition uses two original generated illustration
sheets, `tallinn-posters-1.png` and `tallinn-posters-2.png`. Each sheet is an equal
4 × 4 grid. Their style follows flat Baltic travel-poster graphics: cream paper,
ink blue, brick red, and simplified architectural silhouettes. These are raster
illustrations in a vector-like style, not SVGs or commissioned human artwork.

Skin IDs s1–s16 map in row-major order to sheet 1, and s17–s32 to sheet 2.
`skinArt` in `cosmetics.js` selects the sheet and CSS crop. Subjects include
Kalamaja timber houses, a Tallinn tram, Old Thomas, Pirita convent, the song
festival arch, limestone cliffs, cornflowers and Estonian textile patterns.
All IDs, ownership, rarities and visit rewards remain stable.

`urban-portraits.png` and `s1.svg`–`s24.svg` are previous
editions, retained for reference but not loaded by the current skin renderer
or precache. `f1.svg`–`f24.svg` remain the independent transparent frame art,
with the local frame accents in `cosmetics.css`.

The service worker preloads both current sheets and all 24 frames. Update its
app-shell list and cache version when changing the current artwork.
