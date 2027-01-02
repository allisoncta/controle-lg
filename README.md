# Controle de Casa

Controle remoto pelo celular para TVs LG (webOS), Samsung (2016 em diante), Roku e ar-condicionado LG (ThinQ), Hisense (ConnectLife) e Elgin (Smart Life). Roda no Termux, no Android, em um arquivo só.

## Instalar

1. Instale o Termux pelo site f-droid.org.
2. No Termux, rode:

```
pkg upgrade -y && pkg install -y python
curl -fL -o controle-lg.py https://raw.githubusercontent.com/allisoncta/controle-lg/main/controle-lg.py
python controle-lg.py
```

Nas próximas vezes, digite só `controle`. Para atualizar, use o botão **Atualizar o controle** nos ajustes. Se a ferramenta Internet de Casa estiver no mesmo celular, ela abre junto. O botão **Fechar tudo**, nos ajustes, fecha as duas.

## Lâmpada por infravermelho

O celular antigo precisa ter infravermelho. Nele, instale o Termux e o Termux:API pelo f-droid.org e rode:

```
pkg upgrade -y && pkg install -y python termux-api
curl -fL -o controle-lg.py https://raw.githubusercontent.com/allisoncta/controle-lg/main/controle-lg.py
python controle-lg.py --emissor
```

Digite no controle o código que aparecer. Para o celular antigo voltar a ser um controle comum, rode `controle --controle`.

## Ar-condicionado Elgin

Funciona com o ar que já está no app Smart Life. O controle fala direto com ele pelo Wi-Fi, então só funciona na casa onde o ar está.

1. Em platform.tuya.com, crie uma conta e um projeto em **Cloud** do tipo Smart Home.
2. No projeto, abra **Devices**, **Link App Account** e leia o QR code com o Smart Life.
3. Copie o **Access ID** e o **Access Secret** para a tela **Adicionar ar-condicionado Elgin**.

Os dois códigos servem só para buscar a chave do ar e não ficam guardados. O horário é marcado no próprio Smart Life. Testado até agora só com um ar simulado.

## O que faz

- Várias TVs, Roku e ares, separados por cômodo e por casa.
- Tela inicial com microfone que vale para qualquer aparelho.
- Pedidos por voz ou por escrito, como "liga o ar do quarto e coloca em 22 graus".
- Pedidos pelo relógio: um aviso do celular aparece no relógio e você responde falando. Cada ar também pode ter um botão de ligar e desligar lá. Liga nos ajustes, sem instalar nada.
- Horário para o ar ligar ou desligar. No LG fica gravado no próprio ar, quando o modelo aceita. No Hisense quem manda é o celular, com o Termux aberto.
- Lâmpada com controle infravermelho de 24 botões, usando um celular antigo que tenha infravermelho.
- Painéis que passam para o lado: volume e mídia, canal, apps.
- Atalhos de apps (pela estrela) e cores ajustáveis na própria tela.

## Privacidade

O token da LG, o acesso da Hisense, a chave do ar Elgin, as TVs e os ajustes ficam só no celular, em `~/.controle-lg`. Nunca coloque o token neste repositório. A voz é transformada em texto pelo serviço de voz do navegador.

## Créditos

O registro na TV segue o projeto aiowebostv e o acesso ao ar segue o kit oficial thinqconnect, da LG. Os dois usam a licença Apache 2.0. O acesso ao ar Hisense não é oficial e segue o connectlife-api-connector (licença MIT). O acesso ao ar Elgin segue os projetos tinytuya e tuya-local (licença MIT). Parte do desenho do Disney+ vem do custom-brand-icons (licença MIT) e os logotipos da LG e da Roku vêm do Simple Icons (licença CC0).

# Internet de Casa

Mede a velocidade, a oscilação e as quedas da internet, mostra quem está na rede e bloqueia aparelhos: até liberar, por um tempo ou por horário. O bloqueio foi feito para o modem Sagemcom F@ST da Claro. Também roda no Termux, em um arquivo só, separado do Controle de Casa:

```
curl -fL -o internet-de-casa.py https://raw.githubusercontent.com/allisoncta/controle-lg/main/internet-de-casa.py
python internet-de-casa.py
```

Nas próximas vezes, digite só `internet`. As medições e o acesso ao modem ficam só no celular.

Para ver de fora de casa, deixe um celular antigo em casa, na tomada, com a ferramenta e o Tailscale ligados. Nele, crie uma senha em **Ver de fora de casa** e abra no outro celular o endereço que aparecer. A página só abre no próprio celular e na rede privada do Tailscale.
