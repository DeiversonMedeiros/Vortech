# Vortech Sites

Sistema de acompanhamento de sites (roll-out, documentação e site book). Na internet, o banco e os anexos ficam no Supabase. O site publicado fica na Vercel. O GitHub guarda o código e roda as verificações.

O atalho do Windows na pasta de rede continua usando o SQLite local enquanto `SUPABASE_DB_URL` não estiver definida naquele computador. A publicação na Vercel não usa esse arquivo, nem ZIP, nem IP da rede.

## Arquitetura

- Aplicação: Flask (`app.py`), HTML em `templates/` e JavaScript em `static/`.
- Não é monorepo. A aplicação é a raiz desta pasta.
- Banco remoto: Postgres do projeto Supabase Pro `vortech-sites` (`tjjcjtuabdwnmdfnxfii`).
- A aplicação entra com a role `vortech_app`, que obedece às regras de acesso (RLS).
- Anexos: bucket privado `anexos` no Supabase Storage. A chave de serviço fica só no servidor.
- O navegador fala com o Flask. Ele não recebe a chave de serviço nem a senha do banco.
- Funções da Vercel na região `iad1` (leste dos Estados Unidos, a mais próxima disponível do banco em Ohio).

## Pré-requisitos

- Python 3.12 ou mais novo
- Conta no GitHub `leandro-brilhante`
- Projeto Vercel `vortech-sites` (time `leandro-brilhante`)
- Projeto Supabase `vortech-sites`

## Autenticação dos conectores

No Cursor, em Settings, MCP:

1. Supabase: entrar na conta quando o navegador abrir. O projeto ativo é `tjjcjtuabdwnmdfnxfii`.
2. Vercel: entrar na conta `leandro-brilhante`. O projeto usado é `vortech-sites`.
3. GitHub: entrar na conta `leandro-brilhante`. O repositório já existente é `leandro-brilhante/VORTECH1`.

Não cole token nem senha no chat.

## Variáveis

O arquivo versionado é só o `.env.example`, com exemplos vazios. Os valores reais ficam na Vercel e, no computador, em `.env.local` (este arquivo não entra no Git).

| Nome | Onde vale | Uso |
| --- | --- | --- |
| SUPABASE_URL | servidor | Endereço público do projeto |
| SUPABASE_PUBLISHABLE_KEY | servidor | Chave publicável. Não serve para gravar sozinha |
| SUPABASE_SERVICE_ROLE_KEY | só servidor | Anexos no Storage. Nunca no navegador |
| SUPABASE_DB_URL | só servidor | Conexão da role `vortech_app` |
| SUPABASE_PROJECT_ID | servidor | `tjjcjtuabdwnmdfnxfii` |
| VORTECH_SECRET | só servidor | Assinatura da sessão. Preview e Production usam valores diferentes |
| APP_URL | Production | Endereço público. No Preview a Vercel preenche `VERCEL_URL` |

No computador, depois de instalar a [Vercel CLI](https://vercel.com/docs/cli) e entrar na conta:

```text
vercel link
vercel env pull .env.local
```

Isso grava `.env.local` na sua máquina. Não copie esse arquivo para o repositório.

## Rodar neste computador

```text
python -m pip install -r requirements.txt
python app.py
```

Sem `SUPABASE_DB_URL`, abre o SQLite da pasta (`data\vortech.db`) e o endereço local na porta 5057. Com as variáveis do `.env.local`, lê e grava no Supabase.

## Verificações

```text
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m ruff check pgcompat.py config_ambiente.py armazenamento.py tests
python -m compileall -q app.py banco.py pgcompat.py config_ambiente.py armazenamento.py
python -m pytest -q
```

O GitHub Actions (`.github/workflows/verificacao.yml`) roda esses passos em cada pull request e em cada envio para `main`. Se lint, teste ou compilação falhar, o check fica vermelho.

## Anexos (Storage)

A cópia das tabelas para o Supabase não sobe os arquivos. Se Abrir/Baixar na Vercel
responderem “Arquivo não encontrado”, envie os binários locais:

```text
python scripts/enviar_anexos_storage.py "C:\caminho\da\pasta\com\data\docs"
```

Novos uploads pela aplicação na Vercel já gravam no bucket `anexos` (nome só ASCII).

## Migrations

Os arquivos estão em `supabase/migrations/`. Mudança de tabela entra num arquivo novo. Não altere o banco só pelo painel.

No projeto atual já foram aplicadas:

- `schema_inicial` — tabelas
- `acesso_rls` — regras de acesso e bucket `anexos`
- `sequencias_app` — permissão das sequências
- `funcoes_search_path` — caminho fixo das funções de permissão

A role `vortech_app` é criada antes dessas migrations e não ignora o RLS. Visitante sem login não lê tabela. Gravação exige usuário ativo com permissão de escrita, ou o modo interno de manutenção.

## Preview e Production

- Pull request: a Vercel gera um Preview, se o projeto estiver ligado ao GitHub.
- Branch `main`: deploy de Production, depois dos checks.
- O Preview de hoje usa o mesmo Supabase da Production. Um banco separado para teste (branch do Supabase) pode ter custo e ainda não foi criado.
- Não publique em Production antes de abrir o Preview e entrar no sistema.

## Voltar atrás

1. Na Vercel, abra o projeto `vortech-sites`, Deployments, e promova o deployment anterior que estava saudável.
2. Não apague tabelas nem o bucket `anexos` para “limpar”. Isso apaga os dados da equipe.
3. O SQLite da pasta de rede não é sobrescrito pela publicação.

## Checklist de quem chega agora

1. Receber acesso ao GitHub, à Vercel e ao Supabase.
2. Clonar `https://github.com/leandro-brilhante/VORTECH1`.
3. `vercel link` e `vercel env pull .env.local`.
4. Instalar as dependências e rodar os testes.
5. `python app.py` e entrar com o usuário já cadastrado.
6. Não colocar senha, `.env.local` nem `data/vortech.db` no Git.
