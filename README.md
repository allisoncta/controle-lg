# Controle LG

Controle remoto pelo celular para TVs LG (webOS), Roku e ar-condicionado LG (ThinQ) e Hisense (ConnectLife). Roda no Termux, no Android, em um arquivo só.

## Instalar

1. Instale o Termux pelo site f-droid.org.
2. No Termux, rode:

```
pkg upgrade -y && pkg install -y python
curl -fL -o controle-lg.py https://raw.githubusercontent.com/allisoncta/controle-lg/main/controle-lg.py
python controle-lg.py
```

Nas próximas vezes, digite só `controle`. Para atualizar, use o botão **Atualizar o controle** nos ajustes.

## O que faz

- Várias TVs, Roku e ares, separados por cômodo e por casa.
- Tela inicial com microfone que vale para qualquer aparelho.
- Pedidos por voz ou por escrito, como "liga o ar do quarto e coloca em 22 graus".
- Horário para o ar ligar ou desligar. No LG fica gravado no próprio ar, quando o modelo aceita. No Hisense quem manda é o celular, com o Termux aberto.
- Painéis que passam para o lado: volume e mídia, canal, apps.
- Ordem, atalhos e cores ajustáveis na própria tela.

## Privacidade

O token da LG, o acesso da Hisense, as TVs e os ajustes ficam só no celular, em `~/.controle-lg`. Nunca coloque o token neste repositório. A voz é transformada em texto pelo serviço de voz do navegador.

## Créditos

O registro na TV segue o projeto aiowebostv e o acesso ao ar segue o kit oficial thinqconnect, da LG. Os dois usam a licença Apache 2.0. O acesso ao ar Hisense não é oficial e segue o connectlife-api-connector (licença MIT).
