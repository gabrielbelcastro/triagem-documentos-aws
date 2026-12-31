# Subir na AWS de verdade

> Ainda não foi feito. Os passos 1 e 2 são só seus: conta, cartão, senha e 2FA.
> Preços e regras conferidos em 31/12/2026.

## Quanto custa

1.000 documentos e 2.000 consultas por mês, em `us-east-1` (Virgínia), dólar PTAX de venda a R$ 5,6768:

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

## 1. Criar a conta (você)

1. Abra <https://aws.amazon.com/free/> e clique em criar conta.
2. Escolha o plano **Free**. A AWS diz que a maioria das contas novas não precisa de cartão, mas pode
   pedir para confirmar a identidade.
3. Entre como root, abra **Security credentials** e ative o **MFA**.

## 2. Criar o usuário de trabalho (você, como root)

O root não é usado no dia a dia. No console, em **IAM**:

1. **Policies → Create policy → JSON**: cole `infra/deployer-policy.json`. Nome: `triage-docs-deployer`.
2. **Users → Create user**: nome `gabriel-deploy`, com acesso ao console.
3. Anexe duas políticas: `triage-docs-deployer` e `SignInLocalDevelopmentAccess`.
4. No usuário criado, em **Security credentials**, ative o **MFA**.
5. Não crie access key. O login abaixo usa credencial temporária, de até 12 horas.

## 3. Entrar pelo terminal

Precisa do AWS CLI 2.32 ou mais novo e do Terraform 1.10 ou mais novo. O login abre o navegador:
entre com `gabriel-deploy`.

```powershell
aws login --profile signin --region us-east-1
```

O Terraform lê essa sessão por um segundo perfil (só na primeira vez):

```powershell
aws configure set credential_process "aws configure export-credentials --profile signin --format process" --profile triagem
```

```powershell
$env:AWS_PROFILE = 'triagem'
```

```powershell
$env:TF_VAR_alert_email = 'seu-email@exemplo.com'
```

O resultado deste comando tem de terminar em `user/gabriel-deploy`, nunca em `root`:

```powershell
aws sts get-caller-identity
```

## 4. Primeiro recurso: o alerta de gasto

Orçamento de US$ 5 por mês (R$ 28). Avisa em US$ 1, em US$ 4 e quando a previsão passa de US$ 5. Conta
o gasto antes do crédito; sem isso o crédito esconderia o consumo. **É aviso, não trava.** O orçamento
só com alerta não custa nada.

```powershell
terraform -chdir=infra/budget init
```

```powershell
terraform -chdir=infra/budget apply
```

Confira em **Billing → Budgets**, como root, antes de seguir.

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

Apaga tudo da aplicação, com os arquivos e os registros. O alerta de gasto fica.

```powershell
terraform -chdir=infra/app destroy
```

O arquivo `terraform.tfstate` fica só neste computador. Não o apague antes do `destroy`: sem ele o
Terraform não sabe o que remover.

## O que pode dar errado na primeira vez

- **`AccessDenied`**: a política de permissão nunca rodou em uma conta. A mensagem diz a ação que
  faltou; acrescente só ela em `infra/deployer-policy.json` e atualize a política no console.
- **Layer do Powertools não encontrada**: troque `powertools_layer_version` pela versão da
  [página oficial](https://docs.aws.amazon.com/powertools/python/latest/getting-started/install/).
- **Bedrock**: não confirmei se o plano Free libera modelos da Anthropic. Comece com `rules`.

## Fontes

- Preços: lista pública da AWS, `https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<Serviço>/current/us-east-1/index.json`
  (publicadas entre 10 e 17/12/2026)
- Plano Free: <https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html>
- Login: <https://docs.aws.amazon.com/signin/latest/userguide/command-line-sign-in.html>
- Dólar: PTAX do Banco Central, 31/12/2026
