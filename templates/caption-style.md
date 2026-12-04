# Estilo da legenda queimada — reels Bruno

Implementado em `tools/prep.py` (`write_subs`) e conferido por `tools/lint-captions.py` e `tools/face-check.py`.
Para mudar o estilo, altere as constantes no topo de `prep.py` e este arquivo juntos.

| Item | Valor |
|---|---|
| Fonte | **Bebas Neue** Regular (`templates/fonts/BebasNeue-Regular.ttf`, instalada por `setup.sh`) |
| Caixa | **ALTA** sempre (o texto vem do transcript e é convertido) |
| Tamanho | **80** (ASS `Fontsize`, PlayRes 1080×1920): ~20% menor que o reel #1 v2 |
| Palavra falada | **dourado #F5B800** (ASS `&H0000B8F5&`, BGR), escala 110% |
| Outras palavras | branco #FFFFFF, 100% |
| Contorno / sombra | preto sólido, outline 6, sombra 3 (`BorderStyle 1`): legenda opaca, contraste forte |
| Espaçamento | 2 |
| Palavras por linha | até 3; quebra também em `, . ? !` e em pausa > 0,6 s |
| Pontuação | vírgula e ponto final removidos na tela; `?` e `!` ficam |
| Alinhamento | centro-baixo (`Alignment 2`), margens laterais 80 |
| Posição | `MarginV 440`: base do texto em y≈1480, topo da faixa ≈1390 px |

## Regra do rosto (fixa)
* A legenda fica **sempre abaixo do queixo**, na área segura inferior, nunca sobre boca, queixo ou olhos.
* No reel #3 o queixo vai até y≈1345 (p98; Haar + 5% de margem para a barba). A faixa da legenda começa em ≈1390, e a folga mínima medida quadro a quadro foi de 29 px.
* **Punch-ins** (hook 1,15× e CTA 1,12×) usam o ponto fixo `anchor` = linha do queixo. O rosto cresce para cima e o queixo não desce, então a legenda continua abaixo dele.
* Se outro vídeo tiver enquadramento diferente: `python3 tools/face-check.py reel.json --calibrate` sugere o `anchor` e avisa se a folga ficou apertada. Nesse caso aumente `MarginV`, sem passar de ~500, por causa da interface do Instagram.

## Texto
* Palavra por palavra, sincronizada com o `transcricao.json` (Whisper), já com:
  * correções do brief (`word_fixes` no reel.json, ex.: `cloud` → **CLAUDE**, `comissal` → **COMERCIAL**, `margem` → **MARKETING**);
  * correção de timestamp: palavra que o Whisper pôs em cima de um silêncio medido passa a começar logo depois dele.
    Sem isso a palavra sumia no corte (reel #3: "um relatório").
* **Nunca "CLOUD"** (o lint reprova). Nenhum número que não tenha sido falado.
* Nada de legenda durante a tela final congelada.
