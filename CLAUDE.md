# Regras deste projeto

## Publicar
- A `main` é a versão que os celulares baixam. Pergunte antes de publicar e espere um "pode publicar". Cada ok vale só para aquela publicação.
- Este repositório é público. Nunca coloque aqui senhas, tokens, chaves, e-mails ou dados da casa e da rede.
- Mudou um programa? Aumente o `VERSAO` dele, senão o celular não percebe a atualização.

## Como o projeto é feito
- `controle-lg.py` (Controle de Casa) e `internet-de-casa.py` (Internet de Casa) rodam no Termux, no Android. Cada um é um arquivo só, com a página dentro, e usa apenas a biblioteca padrão do Python.
- Cada marca de TV é uma classe (`TV` para LG, `Samsung`, `Roku`) com os mesmos comandos. Para uma marca nova, siga a da Samsung.
- Com a página fechada, o controle não procura nem conecta em nada (classe `Uso`). Testar a rede inteira (`varrer`) pesa no modem: só quando a pessoa pedir ou se nada for achado.
- Botão que o aparelho não aceita não aparece na tela.

## Testar antes de mostrar
- Telas, no tamanho do Galaxy S23: `node .claude/testes/telas.js PASTA_DOS_PRINTS`. Nada pode ficar cortado, coberto ou fora da tela. Tela nova entra na lista desse teste.
- Samsung simulada: `python3 .claude/testes/samsung.py`
- O arquivo abre sem erro: `python3 controle-lg.py --testar`
- Mudou o visual? Mostre a imagem da tela antes de pedir para publicar.
- Diga com clareza o que foi testado só com aparelho simulado.

## Conversa
- Responda em português simples, com passos curtos e numerados. Ao sugerir, dê uma opção só e diga por quê.
