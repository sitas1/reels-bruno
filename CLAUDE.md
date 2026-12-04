# Reels Bruno — regras fixas de edição

Este arquivo é lido automaticamente por toda sessão nova do Claude Code que abrir este repositório. Ele vale para TODOS os reels do @bruno.sitas, salvo ordem contrária no brief curto de cada vídeo.

## O que é

Edição de talking head do Bruno direto para a câmera, modelo Lucas Gaspar (@lucaasgaspar, reel Dfk-eVvPx7F): ritmo rápido, legenda queimada palavra por palavra, mockups animados por cima do vídeo.

## Fonte

- Bruto: vídeo vertical 720×1280, HEVC, 30 fps. Pode vir em SDR BT.709 (usar como está) ou em HLG HDR de iPhone (bt2020nc, arib-std-b67, bt2020) — nesse caso converter para SDR BT.709 ANTES de editar: `-vf "format=yuv420p10le,tonemap=mobius:desat=0,format=yuv420p"` + `-color_primaries bt709 -color_trc bt709 -colorspace bt709`. O ffmpeg já gira o vídeo do iPhone sozinho ao decodificar — NUNCA aplicar transpose manual.
- Transcrição: JSON com timestamps palavra a palavra (Whisper). Legendas e cortes seguem a transcrição.

## Regras que não mudam

- **REGRA DO ROSTO:** nenhuma animação ou card pode cobrir o rosto dele em nenhum momento. A legenda fica SEMPRE ABAIXO do rosto (abaixo do queixo, na área segura inferior), nunca sobre boca, queixo ou olhos — vale também nos closes/punch-ins.
- **Legenda queimada:** Bebas Neue caixa alta, tamanho ~20% MENOR que o do reel #1 v2 (80 px no reel #3), palavra falada em dourado (gradiente #c39235, #fbf895, #e1c762). Sincronizada com a transcrição, palavra por palavra.
- **Cards:** fundo preto SÓLIDO e opaco, borda dourada de 3 px, contraste forte sobre o vídeo. Tipos: checklist (ex.: TAREFAS DO FINANCEIRO, vai marcando conforme a fala), AGENTE PESSOAL com toggle PILOTO AUTOMÁTICO animando DESLIGADO → LIGADO, cards de setor, tela final "COMENTE <CTA>" + @bruno.sitas. Cards ficam na faixa superior, acima da cabeça — nunca sobre o rosto.
- **"Claude", não "cloud":** o Whisper transcreve "Claude" como "cloud" na fala do Bruno. Quando ele lista ferramentas de IA ou contrasta o agente pessoal com chatbots, a palavra é CLAUDE ("Não é Claude, não é GPT", "Não é Claude, não é automação"). Nunca legendar "CLOUD".
- **Nunca inventar números.** Só usar números que o Bruno fala no vídeo.
- **Cortar silêncios e tropeços. Nunca cortar o CTA.**
- **Velocidade:** renderizar o final já em 1,15x (aplicar o speedup no vídeo e no áudio juntos, na mesma passada do render — as legendas queimadas acompanham automaticamente). O reel #2 ficou em 1,25x como exceção.
- **Não publicar nada.** Só entregar o arquivo final.

## Verificação antes de entregar

- Rodar o lint das legendas e o checklist do EDL ANTES de renderizar (levam segundos e evitam re-render).
- Render em uma passada só (cortes, zoom, cards, legenda e áudio num único ffmpeg), preset veryfast + crf 17.
- Depois do render: preflight + lint, inspeção de frames (cores fiéis ao bruto, rosto livre, legenda abaixo do queixo, CTA intacto), volume ~−14 LUFS.
- A checagem de rosto contra legenda e cards roda sobre a prévia, em paralelo ao final.
- Punch-in no hook e no CTA. Tela final com "COMENTE <CTA>" + @bruno.sitas nos últimos ~2,5 s.

## Por vídeo

Abrir uma sessão nova com este repositório e anexar: o bruto, a transcrição JSON e o brief curto (`brief-modelo.md` preenchido). Pedir "edita o reel #N no padrão". O brief curto tem SÓ o que muda: os momentos dos cards, o CTA e as palavras corrigidas.
