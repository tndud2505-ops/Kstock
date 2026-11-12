# 봉봉이 / Bongbong

KSTOCK의 시그니처 마스코트 **봉봉이 / Bongbong**은 살아 움직이는 차트 캔들입니다.

- Generation date: **2026-11-12**
- **AI-generated** with the built-in `image_gen` tool, one call per pose (plus one rejected first contact attempt).
- The user chose Bongbong (concept #2) over the earlier mascot Padong (파동이), which it replaces.
  The asset file names are unchanged so Bongbong can replace Padong directly.
- Initial generation outputs are preserved at `C:\DeVelop\KIWOM_Data\brand\kstock-mascot-candi\`.
  Website assets and PNG originals live here. Publication receipts are recorded in
  `docs/daily_history/2026-11-12.md` and `docs/daily_history/2026-11-13.md`.

## Concept

봉봉이는 차트의 캔들 하나가 캐릭터가 된 모습입니다. 통통하고 둥근 캔들 몸통이 곧 몸이고,
캔들의 **윗꼬리(심지)** 가 Y자로 갈라진 두 가닥 더듬이가 되며, **아랫꼬리** 는 두 발 사이에
짧게 튀어나와 있습니다. Y자 심지 더듬이와 둥근 사각 몸통이 작은 크기에서도 남는 실루엣입니다.

The drawing feel comes from Korean stock-meme messenger stickers the user supplied: thin wobbly
doodle lines, a mostly white face, tiny dot eyes, pink cheeks and the deadpan humour of a retail
investor (개미) watching charts. Those stickers informed style and mood only; Bongbong's
candlestick body, wick antennae and lower wick are its own design, and no sticker text was copied.

Blue is the brand's calm, trusting colour. Bongbong stays cheerful or comically puzzled, never sad.
The red-up / blue-down arrow eyes appear only in the 404 pose as a meme expression.

## Name

The user named the mascot on 2026-11-12: **봉봉이 / Bongbong**. Korean traders call a
candlestick "봉" (양봉 = rising candle, 음봉 = falling candle), so the name says
"little candle" to anyone who reads charts. "Candi" was the working name during
generation and still appears in the prompts below; it refers to the same character.
On the site the name appears only as a hover tooltip on the images.

They do not represent a market view or advice.

## Poses

| Pose | Action | Use |
| --- | --- | --- |
| contact | Cheerful open smile, offering a small envelope with a red heart seal | 문의 / contact page |
| footer | Upright idle stance, hands on belly, small smile; bolder Y wick for small display | Next to the brand name, down to 26px |
| lost | Holding a phone, red up-arrow and blue down-arrow eyes, small "o" mouth, bent antennae | 404 page |
| about | Cheerful wave with one raised hand | 소개 page title |
| changelog | Holding a wrench, bandage patch on the body | 패치 내역 page title |
| support | Offering a small gold coin with a red heart | 후원 page title |
| privacy | Hugging a small navy padlock | 개인정보처리방침 page title |
| terms | Reading a plain paper scroll | 이용약관 page title |
| disclaimer | Holding a small yellow caution sign | 투자 유의사항 page title |

Identity invariants: plump rounded candlestick body about 1.2× taller than wide; large white face
patch; Y-shaped upper-wick antenna with round dot tips; short lower-wick line between two tiny feet;
thin dark navy doodle line; pink cheeks; no ears, hair, flame or text.

## Palette (prompt targets)

The generated raster keeps slight tonal variation, so these are target values rather than exact pixel values.

| Role | Hex |
| --- | --- |
| Doodle line, dot eyes, antenna tips | `#1E2433` |
| Candle body | `#8CC6F2` |
| Face patch, hands | `#FFFFFF` |
| Cheeks | `#F6A6B5` |
| Red accent (envelope seal, up-arrow eye) / KSTOCK accent | `#EF4B5F` |
| Blue down-arrow eye (404 only) | `#2F6FD6` |
| Phone (404 only) | `#2B3140` |

## Files

| Web asset | Canvas | File size |
| --- | --- | --- |
| kstock-mascot-contact.webp | 240 × 240 | 10,772 bytes |
| kstock-mascot-footer.webp | 96 × 96 | 3,050 bytes |
| kstock-mascot-lost.webp | 240 × 240 | 10,172 bytes |
| kstock-mascot-{about,changelog,support,privacy,terms,disclaimer}.webp | 240 × 240 | 7.8–9.2 KB each |

| Unmodified original | Canvas | File size |
| --- | --- | --- |
| source/kstock-mascot-contact.png | 1254 × 1254 RGBA | 755,110 bytes |
| source/kstock-mascot-footer.png | 1254 × 1254 RGBA | 652,041 bytes |
| source/kstock-mascot-lost.png | 1254 × 1254 RGBA | 705,068 bytes |
| source/kstock-mascot-{about,changelog,support,privacy,terms,disclaimer}.png | Original per-page PNGs | Preserved alongside the three initial poses |

The six page-title poses use the existing `SignatureMascot` component and a
shared title row. Their 72px decorative images retain the Bongbong tooltip and
stay outside the accessibility tree; reduced-motion preferences disable the nod.

## Export process

- Pillow 12.2.0, RGBA throughout, LANCZOS resize.
- Trim to the alpha bounding box (alpha > 1, ignoring invisible alpha=1 specks), keep aspect ratio,
  centre on a square transparent canvas with ~4% padding on the long side (10px at 240, 4px at 96).
- WEBP quality 88, method 6, alpha quality 100, exact transparent RGB.
- Each WEBP was decoded and checked for size, RGBA mode and a full 0–255 alpha range.
- Previewed on white and dark navy, and the footer at a real 26px beside a brand label.

## Caveats

- On white (the KSTOCK site background) all poses and the 26px footer read clearly, including the Y wick.
  On a **dark background** the dark navy line and antenna nearly disappear. A dark-mode variant would need a light outline.
- The 404 phone is angled partly toward the viewer, so the "staring at the phone" action is lighter
  than intended; the arrow eyes carry the expression.
- The first contact attempt (taller body) was rejected because it read as a phone or remote. The accepted
  contact image is the identity reference for footer and lost.

## Exact generation prompts

### Contact — accepted identity reference

Settings: `transparent_background: true`, no reference image.

```text
Use case: illustration-story / original Korean meme-style doodle sticker character.
Asset: CONTACT pose of Candi (캔디), the signature mascot of KSTOCK, a Korean stock chart research website. Exactly ONE full-body character centered on a square TRANSPARENT canvas.

CHARACTER DESIGN (original, not copied from any existing sticker): Candi is a living chart candlestick, drawn as a chubby, squishy blob. Its body is ONE short, plump candlestick body: a soft rounded rectangle only about 1.2 times taller than wide, with very round corners and slightly bulging sides, like a marshmallow. The body is soft sky blue, with a big plain white rounded face patch covering most of the upper front. From the exact top centre grows the candle's upper wick: one short thin line that splits into TWO little antenna sprouts in a small Y shape, each ending in a tiny round dot. From the exact bottom centre a matching short thin lower-wick line pokes down between two tiny round stubby feet. Two short thin noodle arms with little round hands. No ears, hair, hat, screen, buttons or animal features. It must not look like a phone, remote, bottle or wax candle.

FACE: deadpan-cute Korean retail-investor (개미) meme feel: two tiny solid black dot eyes set wide apart, small simple happy open mouth, two soft pink cheek blush ovals. Cheerful, friendly, slightly goofy.
POSE: cheerfully holding out a small white envelope toward the viewer with both little hands at belly height, body leaning slightly forward, one tiny foot lifted. Envelope: simple line flap and one tiny red heart seal, no writing.

STYLE: very simple hand-drawn line doodle sticker, like popular Korean messenger emoticons: thin uniform dark navy/black ink line (#1E2433) with a slightly wobbly marker feel, minimal flat colour, mostly white and soft blue, generous empty space, personality from pose and expression rather than detail. NOT glossy, NOT a thick-outline mascot, no shading, no gradients, no 3D.
PALETTE: line #1E2433; candle body soft blue #8CC6F2; face white #FFFFFF; cheeks pink #F6A6B5; tiny red accent #EF4B5F only on the envelope seal.
COMPOSITION: whole character including both wick sprouts and the lower wick and feet fully visible, about 85% of the canvas, clear transparent padding on all sides.
EXCLUSIONS: no text, letters, Korean characters, numbers, speech bubbles, watermark, backdrop, ground line, shadow, white sticker border, chart line, arrows, sad expression, flame on top.
```

### Footer

Settings: `transparent_background: true`, `referenced_image_paths: ["C:\\DeVelop\\KIWOM_Data\\brand\\kstock-mascot-candi\\source\\kstock-mascot-contact.png"]`.

```text
Use case: identity-preserve / doodle sticker pose variant.
Asset: FOOTER idle pose of Candi (캔디), KSTOCK's living-candlestick mascot.
Input image 1 is the ACCEPTED reference and defines the character. Redraw this exact character; change only the pose and remove the envelope.

KEEP IDENTICAL: the short plump soft-blue rounded candlestick body (about 1.2x taller than wide, marshmallow-like); the big white rounded face patch on the upper front; the thin upper wick line at top centre splitting into TWO antenna sprouts in a small Y with round black dot tips; the thin lower wick line at bottom centre between two tiny round feet; tiny black dot eyes set wide apart; pink cheek ovals; thin wobbly dark navy doodle line; minimal flat colour.

POSE: compact, calm, cosy idle stance facing the viewer, standing still with both feet planted. Both little arms tucked against the sides of the body, hands resting on the belly. Content small closed smile (a simple short curved line), eyes as tiny dots. Body straight and upright so the outline is a simple rounded rectangle topped by the Y-shaped wick antenna. Make the two antenna sprouts and their dot tips slightly bolder and a bit longer than in the reference so the Y silhouette stays readable when the image is shown only 26 pixels tall. No prop.

STYLE: same simple hand-drawn Korean messenger-emoticon line doodle as the reference; thin uniform ink line #1E2433, flat soft blue #8CC6F2 body, white face, pink cheeks #F6A6B5; no shading, gradients, gloss or 3D.
COMPOSITION: exactly one complete character including antenna tips, lower wick and feet, centered on a square true-alpha transparent canvas, about 85% height occupancy, clear padding.
EXCLUSIONS: no text, letters, numbers, speech bubble, watermark, backdrop, ground line, shadow, white sticker border, arrows, chart line, envelope, sad face, flame.
```

### Lost (404)

Settings: `transparent_background: true`, `referenced_image_paths: ["C:\\DeVelop\\KIWOM_Data\\brand\\kstock-mascot-candi\\source\\kstock-mascot-contact.png"]`.

```text
Use case: identity-preserve / doodle sticker pose variant.
Asset: LOST (404 page) pose of Candi (캔디), KSTOCK's living-candlestick mascot.
Input image 1 is the ACCEPTED reference and defines the character. Redraw this exact character; change only pose, expression and prop.

KEEP IDENTICAL: the short plump soft-blue rounded candlestick body (about 1.2x taller than wide, marshmallow-like); the big white rounded face patch on the upper front; the thin upper wick line at top centre splitting into TWO antenna sprouts in a small Y with round black dot tips; the thin lower wick line at bottom centre between two tiny round feet; pink cheek ovals; thin wobbly dark navy doodle line; minimal flat colour.

POSE / EXPRESSION: deadpan, comically bewildered — like a Korean retail investor (개미) staring at a phone screen and not finding what it was looking for. Candi holds a small plain dark phone in one little hand at the side of its body, the screen facing Candi, and turns its face toward the viewer. Its eyes are drawn as meme symbols: the LEFT eye is a small solid red upward arrow and the RIGHT eye is a small solid blue downward arrow, both with thin navy outline, the same size as each other. Mouth is a tiny small round "o" shape (a little open mouth). The two antenna sprouts are bent and tilted in different directions, as if searching for signal. Body tilted slightly. The expression must read as funny, curious and puzzled, never sad, crying or angry. The phone screen is blank dark with no symbols.

STYLE: same simple hand-drawn Korean messenger-emoticon line doodle as the reference; thin uniform ink line #1E2433, flat soft blue #8CC6F2 body, white face, pink cheeks #F6A6B5, red arrow eye #EF4B5F, blue arrow eye #2F6FD6, phone dark #2B3140; no shading, gradients, gloss or 3D.
COMPOSITION: exactly one complete character with phone, antenna tips, lower wick and feet fully visible, centered on a square true-alpha transparent canvas, about 85% occupancy, clear padding.
EXCLUSIONS: no text, letters, numbers, question marks, punctuation, speech bubble, watermark, backdrop, ground line, shadow, white sticker border, chart line, extra arrows besides the two eyes, tears, sweat drops, flame.
```
