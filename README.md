# Painel Meta (versão gratuita)

Coleta as contas de anúncio da Meta de hora em hora (GitHub Actions), grava no Firestore
e mostra num painel com login (GitHub Pages). Tudo no plano gratuito.

## 1. Firebase (gratuito, sem cartão)

1. Acesse https://console.firebase.google.com e crie um projeto.
2. **Authentication** > Começar > ative **E-mail/senha**. Em **Usuários**, crie o seu usuário e confirme o e-mail.
3. **Firestore Database** > Criar banco de dados > modo de produção. Escolha a região `southamerica-east1`.
4. Em **Regras**, cole o conteúdo de `firestore.rules`, troque `SEU_EMAIL@exemplo.com` pelo seu e-mail e publique.
5. **Configurações do projeto** > **Contas de serviço** > **Gerar nova chave privada**. Vai baixar um arquivo `.json`. Guarde-o, ele é secreto.
6. **Configurações do projeto** > **Seus apps** > **Web** (ícone `</>`). Copie o bloco `firebaseConfig`.

Cole os valores de `firebaseConfig` no `docs/index.html`, substituindo os `COLE_AQUI`.

## 2. GitHub (gratuito)

1. Crie um repositório **privado** e envie esta pasta para ele.
2. **Settings** > **Secrets and variables** > **Actions** > **New repository secret**. Crie dois segredos:
   - `META_ACCESS_TOKEN`: o token da Meta.
   - `FIREBASE_SERVICE_ACCOUNT_JSON`: o conteúdo inteiro do arquivo `.json` da conta de serviço.
3. **Actions**: rode o workflow **Coleta Meta** uma vez com **Run workflow** para testar.
4. **Settings** > **Pages**: em Source, escolha a branch `main` e a pasta `/docs`. O painel fica no endereço que o GitHub mostrar.
5. No Firebase, **Authentication** > **Configurações** > **Domínios autorizados**, adicione o domínio do GitHub Pages (algo como `seu-usuario.github.io`).

## Como funciona

- O workflow roda `meta_saldo.py` todo início de hora. Ele grava `contas_meta/atual` (estado atual) e um registro em `historico_meta`.
- O painel lê `contas_meta/atual` depois que você entra com e-mail e senha.
- A regra do Firestore só deixa o seu e-mail ler. Ninguém escreve pelo navegador.

## Rodar no seu computador (opcional)

Crie um `.env` com `META_ACCESS_TOKEN=...` e rode `python meta_saldo.py`. Sem a variável `FIREBASE_SERVICE_ACCOUNT_JSON`, ele só gera os arquivos CSV e HTML.

## Próximos passos

- Google Ads: entra numa etapa seguinte, pelo mesmo workflow.
- Alertas por e-mail: podem ser adicionados depois.
