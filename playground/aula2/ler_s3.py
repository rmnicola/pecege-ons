"""Lê do armazenamento S3 (RustFS) a carga que o limpar.py enviou no passo 6.

Rode depois de terminar o limpar.py:

    python aula2/ler_s3.py
"""

import io
import os

import boto3
import pandas as pd
from botocore.config import Config

s3 = boto3.client(
    "s3", endpoint_url=os.environ["S3_ENDPOINT"],
    aws_access_key_id=os.environ["S3_ACCESS_KEY"],
    aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    region_name="us-east-1", config=Config(s3={"addressing_style": "path"}),
)

# Baixa o arquivo do bucket para a memória e lê o Parquet como DataFrame.
objeto = s3.get_object(Bucket=os.environ["S3_BUCKET"], Key="carga/carga_limpa.parquet")
carga = pd.read_parquet(io.BytesIO(objeto["Body"].read()))

print("Carga lida do S3:", len(carga), "linhas")
print(carga.head())
