# 파동이 / Padong

KSTOCK의 시그니처 마스코트 **파동이 / Padong**.
A living radar-shell sea spirit that notices unusual signals across the market.

- Generation date: **2026-11-12**
- **AI-generated** using the built-in `image_gen` tool, one call per pose (three calls total).
- The contact pose is the accepted identity reference. Footer and lost were generated from that same contact PNG, not from each other.
- Assets only: no site integration, code changes, Git staging/commit/push or deployment is included in this task.

## Concept and brand relationship

파동이는 시장이라는 바다에서 특이한 움직임을 살피는 레이더 소라 정령입니다.
머리 자체가 탐지 기관이며, 얼굴을 감싼 코발트색 C자 테두리가 오른쪽 위의
넓고 둥근 지느러미로 이어집니다. 큰 원형 머리와 한쪽으로 이어지는 지느러미가
소품 없이도 남는 고유 실루엣입니다. 이름은 신호의 '파동'에서 가져왔습니다.

The oversized round face, thick smooth outline, tiny limbs and sparse facial features
share Moa Bear's sticker drawing language. Moa Bear's
`C:/DeVelop/Training_App/assets/stickers-moa/wave.png` and adjacent README were
visually/read-only references for drawing quality and proportions. The mascot's
species, anatomy, silhouette and blue palette are its own. The first generation used
a text prompt; no bear image was passed as an identity reference.

This character represents observing evidence, detecting anomalies and exploring patterns.
It does not represent buy/sell advice, predicted returns or market direction.
Blue means calmness and trust; no downward arrow, falling chart or sad expression is used.

Why selected: the radar-shell anatomy directly expresses scanning, while the asymmetric
crest is recognizable at 26px without a prop or intricate chart marks.

Other concepts considered:
- **캔디 / Candi — candlestick sprite:** direct stock-market association, but a blue body can suggest a bearish candle or an ordinary wax candle.
- **접이 / Jeobi — folded-pattern ray:** converging triangular wings express pattern search, but leave less face area and lose detail at 26px.

## Pose guide

| Pose | Character action | Intended use |
| --- | --- | --- |
| contact | Friendly face, small envelope held in both flippers | 문의 / contact page |
| footer | Compact seated idle pose, relaxed hands and open eyes | Beside the brand name, including 26px display |
| lost | Curious tilted head, hand at cheek, two sonar strokes from its own fin | 404 page |

Identity invariants: circular sky-blue face; broad cobalt band around the left side and
crown; exactly one broad upper-right scanning fin; navy oval eyes and outline;
small pink cheeks; tiny body and limbs. No animal ears, beak, wings or tail.

## Palette

These are the **prompt palette targets**, not a claim that every generated pixel equals
an exact hex value. The raster sources retain subtle generated tonal variation.

| Role | Hex |
| --- | --- |
| Navy outline and facial features | `#183657` |
| Sky-blue face and body | `#75C8F4` |
| Cobalt radar-shell band and sonar strokes | `#3578CF` |
| Optional pale-blue accent | `#D9F2FF` |
| Pink cheeks | `#F7A8B8` |
| Envelope ivory | `#FFF9EF` |
| Tiny envelope seal / KSTOCK accent | `#EF4B5F` |

## Files

| Web asset | Canvas | File size |
| --- | --- | --- |
| kstock-mascot-contact.webp | 240 × 240 | 10,706 bytes |
| kstock-mascot-footer.webp | 96 × 96 | 3,576 bytes |
| kstock-mascot-lost.webp | 240 × 240 | 11,166 bytes |

| Unmodified full original | Canvas | File size |
| --- | --- | --- |
| source/kstock-mascot-contact.png | 1254 × 1254 RGBA | 943,070 bytes |
| source/kstock-mascot-footer.png | 1254 × 1254 RGBA | 919,181 bytes |
| source/kstock-mascot-lost.png | 1254 × 1254 RGBA | 882,106 bytes |

The original full PNGs are copied byte-for-byte from the built-in generator output.
They retain true alpha and are the sources for future variations.

## Web export and verification

- Pillow **12.2.0**, LANCZOS resizing, RGBA throughout.
- Crop bounds use alpha greater than 1 to disregard practically invisible alpha=1
  speckles in the generated transparent margins. Original alpha samples inside the
  crop are retained; the source PNGs are not modified.
- Preserve aspect ratio and center on a square transparent canvas.
- Approximately 4% transparent padding on the limiting dimension: 10px at 240px,
  4px at 96px. The narrower dimension naturally has extra centering space.
- WEBP quality **88**, method **6**, alpha quality **100**, exact transparent RGB handling.
- Decoded all three WEBPs and verified dimensions, RGBA mode, alpha range 0–255
  and fully transparent corners.
- Visually inspected each full generation and exported sizes on white and dark backgrounds.
  The footer was additionally inspected at its actual 26px display size. Its head and
  single crest remain distinguishable; small facial and limb details naturally simplify.
- No text, letters, numbers, watermark, backdrop, ground shadow or white sticker border
  is present in any delivered mascot asset.
- Mild generated tonal variation remains in the sources; these are flat-style raster
  illustrations, not mathematically uniform vector artwork.
- Only the three explicitly rejected files `owl-letter.webp`, `owl-sit.webp` and
  `owl-search.webp` were selected for deletion.

## Exact generation prompts

The following blocks reproduce the exact prompt strings submitted to the built-in tool.

### Contact — accepted identity source

Tool settings: `transparent_background: true`; no image-reference argument.

```text
Use case: logo-brand / original flat 2D character illustration.
Asset: CONTACT pose of Padong (파동이), a distinctive signature mascot for KSTOCK, a Korean public stock evidence and anomaly-scanning website. Generate exactly ONE full-body character, centered on a square TRANSPARENT canvas.

CHARACTER CONCEPT AND SILHOUETTE: A living radar-shell sea spirit, not an ordinary animal wearing equipment. Its oversized head IS a puffy, almost circular radar shell, about 75 percent of its total height. The shell's thick outer rim curls in a SINGLE broad asymmetric crest over the crown and sweeps toward the upper right, ending in one soft blunt fin tip. This substantial integrated curled fin is part of the head anatomy, not a hat, antenna, floating ring, ear, or accessory. A simple cobalt C-shaped inner band follows the upper and left rim of the round sky-blue face and visually connects to the crest: one broad radar sweep, not a complicated spiral. The large sky-blue face is unobstructed. Tiny rounded blue torso, two stubby flipper arms and two short rounded feet. Silhouette signature: round head + one broad curled scanning crest + tiny limbs. No animal ears, beak, horns, wings or tail.

FACE: two small widely spaced navy vertical oval eyes, tiny gentle curved smile, two small soft pink cheek dots. Warm, quietly curious, approachable. Not sad, triumphant or manic.
POSE: friendly contact-page greeting, holding forward a small ivory envelope with BOTH little flipper hands at the lower chest. Envelope has a simple navy folded-flap line and one tiny coral circular seal, no text. Keep the envelope small enough that the head and blue body remain the focal point. Feet comfortably planted, face toward viewer.

DRAWING LANGUAGE: polished flat 2D Korean character sticker illustration, sibling-brand quality to a very simple round-headed bear sticker: oversized rounded head, exceptionally thick smooth dark outline with rounded joins, tiny limbs, sparse facial marks, generous clear shapes, no fine detail. Truly flat solid fills. Readable at small size; avoid an ornate logo or mechanical robot.
PALETTE: deep navy outline and eyes #183657; sky-blue face and body #75C8F4; cobalt radar-shell band #3578CF; pale blue small accent #D9F2FF; subtle pink cheeks #F7A8B8; envelope ivory #FFF9EF and tiny seal #EF4B5F.
COMPOSITION: one complete uncut character occupying roughly 85% of the square, clear transparent padding on every side, clean alpha edges.
STRICT EXCLUSIONS: no text, letters, numbers, watermark, branding, backdrop, ground plane, ground shadow, cast shadow, white sticker border, gradients, glossy 3D highlights, textures, stock-chart prop, upward or downward arrows, price-falling imagery, sadness, magnifying glass, owl, bear, bull, ant. Blue means calm trust, not a falling price.
```

### Footer — derived from contact identity

Tool settings: `transparent_background: true`;
`referenced_image_paths: ["C:\\DeVelop\\Kstock\\public-web\\src\\assets\\mascot\\source\\kstock-mascot-contact.png"]`.

```text
Use case: identity-preserve / flat 2D mascot pose variant.
Asset: FOOTER / compact calm idle pose of Padong (파동이) for KSTOCK.
Input image 1 is the ACCEPTED CONTACT POSE and the authoritative character identity reference. Redraw this exact individual in one new pose. Do not design another mascot.

PRESERVE EXACT IDENTITY: the oversized circular sky-blue face; the broad cobalt C-shaped radar-shell band wrapping up the left side and across the crown; the single large smooth integrated scanning fin sweeping toward upper right; the same thick rounded deep-navy outline; two spaced small navy vertical-oval eyes; pink circular cheeks; tiny curved smile; tiny blue body and flipper limbs. Preserve the head-to-fin relationship, face spacing, outline weight and palette of the reference. The fin grows from the head rim, not a hat, ear, hair accessory or separate object. This creature's head anatomy is a living radar shell.

CHANGE ONLY POSE AND REMOVE ENVELOPE: comfortable, calm seated/idle front-facing pose. Tiny torso tucked immediately under its oversized head; two short rounded feet at the base, little flipper hands resting quietly against its belly. Eyes gently open, small content smile. No envelope, seal or other prop. Compact unified silhouette. The entire creature must read clearly when rendered only 26 pixels high beside a brand name: large simple shapes, no small markings, no floating elements.

STYLE: premium simple Korean flat 2D character sticker, Moa Bear sibling-brand proportions, very smooth bold navy contours and broad solid blue color areas. Prefer fully flat fills with no shading or texture.
PALETTE: outline/eyes #183657; sky blue #75C8F4; cobalt #3578CF; pale blue #D9F2FF only if needed; cheeks #F7A8B8. Match the reference's perceived colors.
COMPOSITION: exactly one complete full-body character, centered on a square true-alpha transparent canvas, roughly 85% occupancy, clear padding on every side, no clipped fin or feet.
EXCLUDE: text, letters, numbers, watermark, backdrop, ground, shadows, white sticker border, gradients, glossy highlights, texture, extra antennae, animal ears, beak, tail, wings, props, motion marks, arrows, stock chart, sadness. Blue is calm trust, not a falling price.
```

### Lost — derived from contact identity

Tool settings: `transparent_background: true`;
`referenced_image_paths: ["C:\\DeVelop\\Kstock\\public-web\\src\\assets\\mascot\\source\\kstock-mascot-contact.png"]`.

```text
Use case: identity-preserve / flat 2D mascot pose variant.
Asset: LOST / searching 404-page pose of Padong (파동이), the KSTOCK living radar-shell spirit.
Input image 1 is the ACCEPTED CONTACT POSE and authoritative identity reference. Keep exactly this character; change only pose, expression and envelope removal.

LOCK THE CHARACTER: oversized circular sky-blue face; one broad cobalt C-shaped radar-shell band from the lower left around the left edge and crown, flowing into a single broad blunt scanning fin on the upper right; thick smooth deep-navy outline; widely spaced tiny navy oval eyes; small pink round cheeks; tiny blue torso, two flipper arms and two rounded feet. Preserve the reference's facial placement, body proportions, head contour and distinctive fin. The asymmetric curl is biological radar anatomy, not a hat, hair, animal ear or separate equipment.

POSE / EXPRESSION: curious and mildly puzzled, actively listening for a missing signal. Head tilted subtly toward its own upper-right scanning fin, eyes looking in that same direction. One little flipper rests against the cheek in a thoughtful listening gesture; the other hangs relaxed beside the small torso. Feet close together. Mouth a very small neutral round 'o' drawn only as a facial feature, never a written letter. Not sad or worried. The integrated fin is the search organ: add EXACTLY TWO short simple curved cobalt sonar strokes just beyond the fin tip, with clear separation from the character and no surrounding rings. Keep the full fin silhouette intact and recognizably identical to the reference. No envelope or other prop, no magnifying glass, no question marks.

STYLE: polished minimal flat 2D Korean character sticker, very thick rounded outlines, broad clean blue shapes, tiny limbs, readable small; same family as the contact reference. Solid-color fills, minimize texture and shading.
PALETTE: navy #183657, sky blue #75C8F4, cobalt #3578CF, pale blue #D9F2FF if needed, pink cheeks #F7A8B8. Match reference perceived colors.
COMPOSITION: exactly one complete uncut full-body character and two compact sonar strokes, centered together on square true-alpha transparent canvas, roughly 85% occupancy, clear padding around all extremities. Keep sonar strokes close so they do not shrink the character unnecessarily.
STRICT EXCLUSIONS: text, letters, numbers, punctuation symbols, watermark, backdrop, ground plane, ground shadow, cast shadow, white sticker border, gradients, glossy 3D highlights, texture, extra antennas, animal ears, wings, beak, tail, chart props, arrows, falling-price imagery, sadness, tears. Blue represents calm trust.
```

