# Subir na AWS de verdade

> Feito em 31/12/2026, numa conta do plano Free em Ohio (`us-east-2`). Preços e regras conferidos no mesmo dia.

## Quanto custa

1.000 documentos e 2.000 consultas por mês, em `us-east-2` (Ohio), dólar PTAX de venda a R$ 5,6768:

| Situação | Por mês |
|---|---|
| Conta nova no plano Free | **R$ 0** cobrado: consome crédito |
| Depois, com as faixas sempre gratuitas | cerca de **R$ 0,05** (US$ 0,009) |
| Sem nenhuma faixa gratuita | cerca de **R$ 2,73** (US$ 0,48) |
| Trocando as regras pelo Claude Haiku 5.5 no Bedrock | mais **R$ 1,48** (US$ 0,26) |

São estimativas, não fatura. No pior caso, os dois maiores pesos são a fila parada, que a Lambda
consulta o tempo todo (US$ 0,26, supondo 5 leitores), e os dois alarmes (US$ 0,20). O Bedrock supõe
600 tokens de entrada e 400 de saída por documento.

**Plano Free:** US$ 100 de crédito ao criar a conta e até mais US$ 100 por atividades. Dura 6 meses
ou até o crédito acabar; então a conta fecha sem cobrar. Vale só para quem nunca teve conta AWS.
Não ative o AWS Organizations nem o IAM Identity Center: isso muda a conta para o plano pago.

## 1. A conta

Foi criada pelo cadastro novo da AWS, em que cada conta é um **projeto**. Muda três coisas em relação
aos tutoriais mais antigos:

- não existe usuário root: o dono é o login pessoal (AWS Builder ID), que é administrador;
- usuário do IAM não entra no console. A permissão mínima vira um **papel**, criado no passo 4;
- o projeto só aceita a própria região, além dos serviços globais.

Falta ativar o **MFA** (só você): em **Segurança**, primeiro **Adicionar e-mail de recuperação**, depois
**Registrar dispositivo**.

Não clique em **Continue com a ativação** (recursos avançados) nem em upgrade: os dois levam ao plano pago.

## 2. Entrar pelo terminal

Precisa do AWS CLI 2.32 ou mais novo e do Terraform 1.10 ou mais novo. O login abre o navegador, e você
escolhe o projeto. A credencial é temporária; não crie access key.

```powershell
aws configure set region us-east-2 --profile signin
```

```powershell
aws login --profile signin
```

No fim ele oferece configurar um complemento para agentes de IA; não é preciso (`n`).

O Terraform lê essa sessão por um segundo perfil (só na primeira vez):

```powershell
aws configure set credential_process "aws configure export-credentials --profile signin --format process" --profile triagem-admin
```

```powershell
$env:AWS_PROFILE = 'triagem-admin'
```

```powershell
$env:TF_VAR_alert_email = 'seu-email@exemplo.com'
```

## 3. Primeiro recurso: o alerta de gasto

Orçamento de US$ 5 por mês (R$ 28). Avisa em US$ 1, em US$ 4 e quando a previsão passa de US$ 5. Conta
o gasto antes do crédito; sem isso o crédito esconderia o consumo. **É aviso, não trava.** O orçamento
só com alerta não custa nada.

```powershell
terraform -chdir=infra/budget init
```

```powershell
terraform -chdir=infra/budget apply
```

## 4. O papel com permissão mínima

Último passo feito como administrador. Cria o papel `deployer-triage-docs`, que só mexe no que começa
com `triage-docs-`. A exceção é o API Gateway, que não filtra por nome: lá ele alcança qualquer API HTTP da região.

```powershell
terraform -chdir=infra/access init
```

```powershell
terraform -chdir=infra/access apply
```

O perfil `triagem` passa a usar esse papel (só na primeira vez):

```powershell
aws configure set role_arn (terraform -chdir=infra/access output -raw role_arn) --profile triagem
```

```powershell
aws configure set source_profile triagem-admin --profile triagem
```

```powershell
aws configure set region us-east-2 --profile triagem
```

```powershell
$env:AWS_PROFILE = 'triagem'
```

O resultado deste comando tem de conter `assumed-role/deployer-triage-docs`:

```powershell
aws sts get-caller-identity
```

## 5. Subir

O `apply` mostra a lista do que vai criar e só segue se você digitar `yes`.

```powershell
terraform -chdir=infra/app init
```

```powershell
terraform -chdir=infra/app apply
```

Confirme o e-mail da AWS sobre os alarmes. Sem esse clique eles não chegam.

## 6. Conferir

Envia uma nota boa, uma ruim e a boa de novo; consulta a API com e sem assinatura.

```powershell
uv run python scripts/smoke_test.py
```

Com a fila de falhas (cerca de 15 minutos) e o e-mail de alarme:

```powershell
uv run python scripts/smoke_test.py --dlq
```

## 7. Destruir

Apaga tudo da aplicação, com os arquivos e os registros. Ficam o alerta de gasto e o papel
`deployer-triage-docs`, que não custam nada. Em um terminal novo, entre de novo e refaça as variáveis:

```powershell
aws login --profile signin
```

```powershell
$env:AWS_PROFILE = 'triagem'
```

```powershell
$env:TF_VAR_alert_email = 'seu-email@exemplo.com'
```

```powershell
terraform -chdir=infra/app destroy
```

O arquivo `terraform.tfstate` fica só neste computador. Não o apague antes do `destroy`: sem ele o
Terraform não sabe o que remover.

## O que pode dar errado

- **`AccessDenied`**: na primeira subida faltou só `apigateway:TagResource`, já incluída. Se aparecer
  outra, a mensagem diz a ação que faltou; acrescente só ela em `infra/deployer-policy.json` e repita o `apply` do passo 4 com o perfil
  `triagem-admin`.
- **Layer do Powertools não encontrada**: troque `powertools_layer_version` pela versão da
  [página oficial](https://docs.aws.amazon.com/powertools/python/latest/getting-started/install/).
- **Bedrock**: não confirmei se o plano Free libera modelos da Anthropic. Comece com `rules`.

## Fontes

- Preços: lista pública da AWS, `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<Serviço>/current/us-east-2/index.json`
  (publicadas entre 10 e 17/12/2026)
- Plano Free: <https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html>
- Conta por projeto: <https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html>
- Login: <https://docs.aws.amazon.com/signin/latest/userguide/command-line-sign-in.html>
- Dólar: PTAX do Banco Central, 31/12/2026
