# Passagem de sessão: sprites 128x128 para a Godot

Escrito em 17/12/2026 para uma sessão nova continuar o trabalho. Leia este arquivo inteiro antes de agir. As regras do `CLAUDE.md` da raiz continuam valendo, em especial: **não fazer commit nem push sem o dono pedir** e perguntar em caso de dúvida em vez de inventar.

## Direção nova

O dono decidiu tirar o jogo da Web e levá-lo para a **Godot, top-down 2D**. O primeiro passo é refazer os sprites. Nenhum código do app web foi alterado (`apps/`, `packages/`, `docs/` antigos intactos). A migração em si (motor, tile, câmera, servidor) **ainda não foi discutida**.

Pedido original do dono, que vale para todo sprite:

- Base mínima de **128x128 px**. Alguns sprites podem ser maiores. Depois só se muda a escala do sprite no motor, nunca a resolução.
- **Pelo menos 10 quadros** em sprites animados, com mais atenção a árvores e NPCs. Entregamos 12.
- Detalhe bem feito.
- Praticidade, economia e eficiência. Um auditor confere que tudo foi cumprido e que nada além do pedido foi feito.
- **Figma por Computer Use, não por MCP.** O dono pediu isso expressamente.

## Onde está tudo

Branch `claude/sweet-hawking-b1ngqp`, commit `73fd1c3` (artes e scripts). Esta nota vem num commit seguinte.

| Categoria | Pasta em `arte/godot/` | Script em `scripts/arte/` | PNGs | Conteúdo |
|---|---|---|---|---|
| Árvores | `arvores/` | `gen_arvores_128.py` | 96 | 8 espécies x 12 quadros: arvore_morta, betula, carvalho, carvalho_outonal, cipreste, pinho, pinho_nevado, salgueiro |
| Aldeões | `aldeoes/` | `gen_aldeoes_128.py` | 144 | 6 ofícios (fazendeiro, ferreiro, lenhador, mineiro, ocioso, sabio) x `andar` e `trabalhar` x 12 |
| Aventureiros | `aventureiros/` | `gen_aventureiros_128.py` | 192 | 4 classes (lanceiro, cavaleiro, mago_do_tempo, arqueiro) e 4 Ecos x `andar` e `atacar` x 12 |
| Construções | `construcoes/` | `gen_construcoes_128.py` | 156 | 12 em 128x128 mais castelo em 256x256, x 12 |
| Props e recursos | `props/` | `gen_props_128.py` | 216 | madeira, recurso_pedra, comida, ferro, ouro, saber, pedra, pedra_minerio, pedregulhos, rocha_grande, fogueira, poco, placa, cerca, flores, arbusto1..3, x 12 |
| Eventos, expedições, futuro | `eventos/` | `gen_eventos_128.py` | 192 | `evento_*`, `expedicao_*`, `futuro_*`, 16 sprites x 12 |

Cada pasta tem um `_folha_contato.png` (conferência, não é sprite). Nomes: `<nome>_<NN>.png` com NN de 01 a 12 (aldeões e aventureiros: `<nome>_<anim>_<NN>.png`).

Regerar: `python3 -I scripts/arte/gen_<categoria>_128.py [nome ...]`. Depende só de PIL e numpy. Tudo é determinístico (semente fixa). Use `python3 -I` e não deixe `__pycache__` no repo.

## Critérios de qualidade e como o auditor mede

- Alpha só 0 ou 255, sem antialiasing. Menos de 40 cores por animação. 12 quadros com md5 distintos. Loop sem emenda (12 volta ao 1).
- **Movimento:** diferença média por pixel (0 a 255), no canvas inteiro, RGBA, com mudança de alpha contando 255, entre pares consecutivos e na emenda 12 para 01. Metas: árvores e NPCs média acima de 4,5 (aventureiros e eventos acima de 4), construções média de 3,5 e pior par de 2,5, props acima de 2.
- Determinismo: o script rodado numa cópia temporária tem de gerar md5 idêntico ao do repo.
- Base fixa: as linhas inferiores (de 120 para baixo, no caso de 128 px) idênticas em todos os quadros. O capim animado das construções (linhas 116 a 119) é movimento de propósito.

## Estado

- **Construções: aceitas pelo dono** e commitadas. Passaram na segunda rodada do auditor (média mínima 3,72, pior par mínimo 2,89).
- Árvores, aldeões, aventureiros, props e eventos: gerados e aprovados pelo auditor em contagem, dimensões, alpha, md5 e determinismo. **O dono ainda não aprovou a qualidade visual** dessas categorias.
- Linha de base (última linha opaca) por categoria: personagens 121, construções 123 (castelo 252), props 125, árvores e eventos 125 a 127. Não há uma linha de chão unificada. Ajustar o pivô por categoria na Godot.

## Fraquezas visuais conhecidas (candidatas a refino)

- **Aldeões:** braços e mãos grossos ("salsichas"), cabeça pequena para o corpo, golpes no ar (sem tronco, pedra ou solo), enxada do fazendeiro parece machado, barba do ferreiro parece capacete, pivô do ferreiro em `trabalhar` deslocado (x=52 contra x=64).
- **Aventureiros:** centro dos pés em x=62 (não 64). Golpes e efeitos cortados na borda direita (anel do mago, flecha, ponta da lança). Lança curta. Lanceiro anda com a lança erguida. Mago parece pequeno perto do cajado. Os Ecos são só tom, sem alpha parcial.
- **Árvores:** movimento dos pares mais lentos entre 2,9 e 3,5 em morta, bétula, carvalho e cipreste. Cipreste é uma massa única. Pinho e pinho nevado ainda parecem iguais. Emenda 12 para 1 do salgueiro (16,5) pode parecer agitada.
- **Eventos:** camadas de nuvem e névoa repetitivas, carroça sobre o cavalo no mercador, arco de água do incêndio mal legível, ruído horizontal no pântano, halo de dither extra no castelo e na torre futuros.
- **Props:** brilho de pedras e metais mais forte que sutil, lingote de ferro fraco, detalhe denso que suja ao reduzir.
- **Construções:** casa, forja e scriptorium dependem muito de fumaça e sombra de nuvem para o movimento. Cume da pedreira e bandeira das ruínas ainda "gráficos".
- Todo movimento só foi medido por números. **Ninguém viu o loop rodando.** Só na Godot dá para julgar.

## Decisões já tomadas

- Método: **código procedural** (descartados IA de imagem e híbrido).
- Piloto foi árvores, depois escala para o resto.
- Personagens com **uma direção** (virados para a direita). A Godot espelha com `flip_h`. As 4 direções ficam para depois.
- **Fora desta leva:** terreno, rio, estrada, névoa, montanhas, ícones e marca. Dependem do tamanho de tile da Godot, ainda não escolhido.

## Pendências

1. **Subir ao Figma por Computer Use.** Não foi feito: a sessão anterior rodava na nuvem e não alcançava o computador do dono. Arquivo "Cronarca - Telas", fileKey `e6AYbKy8d1uUd5gIYC857u`, página `Sprites` (nodeId `12:459`). Plano: uma seção por categoria, escala inteira de 4x, sem suavização, nomes `<nome>_<NN>`. O Figma atual tem cerca de 281 mestres (16 a 160 px, no máximo 2 quadros) e nenhuma árvore animada. A sessão anterior criou o frame vazio `215:3360` ("Importados da pasta - pendentes", 64 retângulos de placeholder) no fim da página (y=14410). **Pode ser apagado ou reaproveitado.** Nada existente no Figma foi alterado.
2. Decidir o `castelo_v2.zip` (raiz do repo): os 8 quadros diferem dos de `apps/frontend/public/sprites/cena/castelo_*.png` em 159 a 185 pixels por quadro.
3. Refinos visuais acima, por prioridade do dono.
4. Sprites para as 4 direções dos personagens.
5. Terreno, rio, estrada, névoa, montanhas e ícones, quando o tile for definido.
6. Os sprites antigos do projeto (48x48 e 32x32) continuam em `apps/frontend/public/`. Os novos não os substituem, porque o app web não foi tocado.

## Contexto do projeto (análise inicial desta sessão)

- Monorepo: `packages/game-core` (regras e dados em `data/`), `apps/backend` (Express, Prisma, Zod), `apps/frontend` (Next 16, mapa em Canvas 2D). Esquema do estado na versão 12. Servidor é a autoridade.
- Os documentos em `docs/` estão **atrás do git**: a numeração dos portões diverge entre VISAO, PLANO e HANDOFF, e a MAPA_SPEC ainda cita a MUNDO_SPEC (cancelada). Portões concluídos: 0, 16, 17, 18, 20, 21, 22 e a progressão do clique (esquema 12). O próximo seria o Portão 23, mas o dono mudou de direção.
- Violação do texto do CLAUDE.md: as ações `clicar` e `alocar_aldeoes` enviam `quantidade` (`packages/game-core/src/acoes.ts`). O servidor limita pelo estado. O handoff se contradiz sobre isso (linhas 65 e 207).
- O código de áudio (`apps/frontend/lib/musica`) não está neste checkout, embora o registro diga que foi aplicado em 18/11 sem commit.
- Não existe caminho de deploy documentado no repositório.

## Ambiente

A sessão anterior criou o ambiente pessoal em nuvem `cronarca`, que libera `mcp.figma.com`. Ele só vale para sessões na nuvem. Uma sessão no computador do dono não usa isso.
