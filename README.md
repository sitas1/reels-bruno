# reels-bruno — padrão de edição

Talking head vertical do Bruno → reel 1080×1920, 30 fps, H.264 + AAC, **1,15×**, −14 LUFS, legenda palavra por palavra e cards.
Tudo sai de **um arquivo por vídeo**: `reel.json` (modelo: `templates/reel.example.json` = reel #3).

## Por vídeo
```bash
bash tools/setup.sh                                   # 1x por sessão (~30 s)
# pasta do vídeo: bruno4-raw.mp4, transcricao.json, reel.json (copiar o exemplo e editar)
python3 tools/face-check.py reel.json --calibrate     # sugere "anchor" (linha do queixo)
python3 tools/prep.py reel.json                       # cortes, legendas, PNGs dos cards (~10 s)
python3 tools/edl-checklist.py reel.json && python3 tools/lint-captions.py reel.json
(tools/render.sh reel.json preview && python3 tools/face-check.py reel.json) &   # prévia 540x960 + rosto
tools/render.sh reel.json                             # final, uma passada só
wait; tools/preflight.sh reel.json                    # preflight + lint + folha de frames
```
Só entregar com `RESULT: ALL PASS`, `FACE: OK` e a folha de frames conferida a olho.

## O que muda por vídeo (reel.json)
`source`, `transcript`, `output`, `cta_start`, `punch_in` (hook/CTA), `extra_cuts` (tropeços),
`word_fixes` (palavras do brief), `forbidden_caption_words`, `required_caption_phrases`, `cards` (tipo, texto, tempos).

## Regras fixas (embutidas nos scripts)
* **Rosto:** nada cobre o rosto; cards só na faixa de cima; legenda sempre abaixo do queixo, inclusive nos punch-ins.
* Cards e legenda sólidos e opacos: fundo #0D0D0F, borda dourada #F5B800 de 3 px, Bebas Neue.
* **Nunca inventar números** (o lint reprova número em card e número que não foi falado).
* **Nunca cortar o CTA** (nenhum corte depois de `cta_start`; o lint confere palavra por palavra).
* **"CLAUDE", nunca "CLOUD"**.
* Cores fiéis ao bruto SDR BT.709: sem grade, sem HDR, sem transpose.
* 1,15× aplicado no render final (vídeo e áudio juntos); a tela final congelada dura 2,5 s já em 1,15×.

## Arquivos
| | |
|---|---|
| `tools/setup.sh` | instala Bebas Neue, OpenCV 4, confere ffmpeg (libass/libx264) e Chrome |
| `tools/prep.py` | transcript + correções → EDL (grid de quadros) → `subs.ass` → PNGs dos cards → `timeline.json` |
| `tools/render.sh` | render em **uma passada** (`render_graph.py`): veryfast + crf 17; `preview` = 540×960 |
| `tools/edl-checklist.py` | EDL antes do render: grid, cortes só em silêncio, nenhuma palavra perdida, CTA inteiro, zooms |
| `tools/lint-captions.py` | legenda e cards × transcrição: palavras, correções, CLOUD, números, CTA, estilo |
| `tools/face-check.py` | rosto × cards × legenda, quadro a quadro (prévia ou final); `--calibrate` no bruto |
| `tools/preflight.sh` | pós-render: specs, cor BT.709, 1,15×, duração, LUFS + lint + folha de frames |
| `tools/reel_lib.py` | lógica compartilhada (inclui os fixes de grid de quadros e de timestamp) |
| `templates/cards.html` | visual dos cards (abra no navegador para ver as animações) |
| `templates/caption-style.md` | estilo da legenda |
| `templates/reel.example.json` | config completa do reel #3 |
| `templates/fonts/` | Bebas Neue (SIL Open Font License 1.1) |
