# M.O.N.D.A.Y. — Promo Ad Production & Generative Shot-List

This document pairs with `Ad/` and `Ad/generate_promo.py` to produce the 45-second M.O.N.D.A.Y. product film using **HyperFrames** (deterministic HTML-to-video rendering via headless Chromium + FFmpeg), **Edge-TTS / local TTS** for a calm, soft-spoken male voiceover, and **Whisper** timestamp alignment for captions.

---

## 1. 45-Second Voiceover Script

1. **[00:00 – 00:07]** Most assistants live in someone else's cloud. M.O.N.D.A.Y. runs on your desk, inside a local Windows shell you can see.
2. **[00:07 – 00:15]** Type or speak a request. MasterPlanner routes it through patterns, six classical ML and XAI modules, and optional local Ollama—with remote models strictly restricted to answering.
3. **[00:15 – 00:25]** Before anything irreversible happens, M.O.N.D.A.Y. stops. It quotes an estimated duration, shows the exact action, and waits for your explicit approval.
4. **[00:25 – 00:34]** Decline, and nothing executes. Approve, and the specialist agent completes the work with an evidence-bearing result recorded in local SQLite history.
5. **[00:34 – 00:45]** Six machine learning modules. Explicit human control. Open core under Apache 2.0. M.O.N.D.A.Y.—ready when you are.

---

## 2. Generative Video Shot-List (Sora / Runway / Kling / Veo Reference Prompts)

Use these prompts if augmenting the deterministic screen-capture film with macro live-action B-roll:

- **Shot 01 (00:00 – 00:07) — Desk Presence:**
  `Macrocinematic 35mm shot, anamorphic shallow depth of field. Brushed dark titanium desk surface in a dimly lit studio, subtle warm amber reflection on a matte glass monitor bezel, fine dust motes drifting slowly through a narrow rim light. Grounded, tactile, 24fps.`
- **Shot 02 (00:07 – 00:15) — Neural Signal Routing:**
  `Extreme close-up of structured golden-amber optical filaments pulsing along a dark obsidian circuit plane, clean geometric precision, zero lens flare, slow lateral dolly, 24fps.`
- **Shot 03 (00:15 – 00:25) — The Confirmation Pause:**
  `Over-the-shoulder shot of a developer's hand resting calmly near a mechanical keyboard on a dark desk, screen softly illuminating the face in warm amber light as the interface pauses for confirmation. Unhurried, realistic, 24fps.`
- **Shot 04 (00:25 – 00:34) — Local Audit:**
  `Crisp macro shot of a single keystroke followed by a quiet, decisive amber status line settling on a dark OLED display. Minimalist, tactile, 24fps.`
- **Shot 05 (00:34 – 00:45) — Closing:**
  `Slow pull-back from a glowing molten-gold particle sphere centered on a frameless dark desktop window, settling into balanced negative space. 24fps.`

---

## 3. Running the Deterministic Renderer

```powershell
python Ad/generate_promo.py
```

Outputs are written to `Ad/monday-promo.mp4`, `Ad/captions.srt`, `Ad/captions.vtt`, and synced to `monday-site/public/promo/monday-promo.mp4`.
