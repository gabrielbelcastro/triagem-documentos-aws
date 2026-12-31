# Serverless document triage on AWS

Someone drops an invoice file in a bucket. Seconds later it is either a clean record or a rejected
document with every reason listed, and an HTTP API answers for both. A file sent twice is stored
once. A file the system could not process is kept in a separate queue and sets off an alarm.

All documents here are made up.

```mermaid
flowchart LR
    U[File in S3<br/>incoming/] -->|notification| Q[SQS queue]
    Q -->|batches of up to 10| C[Lambda consumer<br/>extract, validate]
    C -->|write once| T[(DynamoDB)]
    Q -->|5 failed attempts| D[Dead-letter queue]
    D --> A[CloudWatch alarm] --> E[Email]
    R[Signed request] --> G[API Gateway] --> L[Lambda API] --> T
```

## What has actually run

| | Status |
|---|---|
| Python code and the whole flow, S3 to API | 50 tests pass on [moto](https://github.com/getmoto/moto), which **simulates** AWS |
| The SQS → Lambda trigger | Simulated by about 30 lines in `tests/conftest.py`; the real one is AWS's |
| Terraform files | `fmt` and `validate` pass. `apply` and `destroy` of the application ran against a local moto server, without the public Powertools layer and the redrive allow policy, which moto does not support |
| Budget stack | `validate` passes; moto does not implement what `apply` needs |
| Deployer role | Created, assumed and destroyed on moto, which does not enforce permissions. Every action name was checked against the AWS service reference; never used in an account |
| Bedrock extractor | Tested against stubbed answers; no real model call |
| **Real AWS** | **Not deployed yet** |

## Run the tests

Needs [uv](https://docs.astral.sh/uv/). No AWS account, no Docker.

```
uv sync
uv run pytest -q
```

## Decisions

| Decision | Why |
|---|---|
| The document id is the SHA-256 of the content | SQS may deliver twice and people re-send files. Both become the same id |
| Conditional write in DynamoDB | Checking first and writing later leaves a gap between two workers. The condition closes it |
| Bad document ≠ failed processing | A wrong CNPJ stays wrong on retry, so it is stored as `INVALID`. A timeout may pass, so it is retried, 5 times, then goes to the dead-letter queue |
| Partial batch responses | One broken message does not make the other nine run again |
| Alarm on the dead-letter queue, not on Lambda errors | With partial responses, a batch with failures can still count as a successful run |
| At most 2 consumers at once | A flood of files makes a longer queue, not a bigger bill |
| Extractor behind an interface | Rules by default: free and predictable. Claude on Amazon Bedrock is one setting away, and its answer goes through the same validation |
| Terraform instead of AWS SAM | It covers the budget and the alarms with the same tool, and works outside AWS. The cost is packaging the function and keeping the state file myself |
| Budget in its own stack | It exists before anything that can spend, and survives `destroy` |
| A role for the deploy | The console login of the account is an administrator. It creates the budget and this role; the application goes up with the role, limited to names starting with `triage-docs` |

## Limits

- The API lists the newest 50 documents per status at most, without pagination.
- To process the same content again, its record has to be deleted first.
- Two different files uploaded at the same moment under the same name: the bucket is not versioned,
  so only the last one is read.
- Only plain text files. A PDF or a photo would need OCR before the extractor.
- The Terraform state is local, which is fine for one person and wrong for a team.
- The deployer can create roles and functions with the `triage-docs-` prefix, so it could grant itself
  more through a function. A shared account would need a permissions boundary.

## Deploy and cost

[docs/subida.md](docs/subida.md) (in Portuguese) has the account setup, the commands to deploy and
destroy, and the cost with its sources.

## Credits

- The S3 → SQS → Lambda → DynamoDB pattern is a common one. I compared with
  [`s3-sqs-lambda-dynamodb`](https://github.com/aws-samples/serverless-patterns/tree/main/s3-sqs-lambda-dynamodb)
  from AWS Serverless Land, written in CDK. No code was copied; the duplicate protection, partial
  failures, dead-letter queue, validation, API and alarms are not in it.
- [Powertools for AWS Lambda](https://github.com/aws-powertools/powertools-lambda-python) (MIT-0) for
  logs, batches and routes; [moto](https://github.com/getmoto/moto) (Apache-2.0) for the tests.
- Built with the help of Claude Code.

## Resumo em português

Triagem de documentos sem servidor na AWS: o arquivo entra no S3, passa por uma fila SQS, uma Lambda
em Python extrai e valida os campos e grava no DynamoDB sem duplicar. A consulta é por API assinada.
O que falha cinco vezes vai para uma fila separada e dispara um alarme. Até aqui tudo rodou
**simulado**, com 50 testes; ainda não foi publicado em uma conta AWS.
