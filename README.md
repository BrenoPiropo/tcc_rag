# RAG dos Anais da SIC/UESC

O projeto recupera passagens dos Anais, gera respostas com indicação das fontes e consulta um grafo de trabalhos, edições e orientadores. [Leia a monografia](Monografia_final_breno_goncalves_piropo.pdf).

## 1. Preparar o ambiente

Na raiz do repositório, use PowerShell 7.4 ou posterior, Python 3.12, Docker Desktop e Ollama. Execute os blocos na mesma sessão.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
python --version
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-embeddings.txt -r requirements-web.txt pypdf==6.21.4 transformers==5.22.2 numpy==2.5.4
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item .env.example .env }
```

Abra o `.env` e escolha a senha local do PostgreSQL antes de criar o volume. Os comandos abaixo usam o banco `rag_anais` e o usuário `rag_user`.

## 2. Coletar os Anais e preparar o texto

Ajuste o diretório de destino. Para reutilizar uma coleta, defina `$corpusRoot` para a pasta que contém os PDFs e `controle/manifesto.csv` e prossiga para a auditoria. O conteúdo disponível no portal pode mudar entre coletas.

```powershell
$corpusRoot = 'D:\tcc_sic'  # Ajuste para um diretório com espaço disponível.
.\scripts\download_anais_uesc.ps1 -OutputRoot $corpusRoot -Editions @(1, 2, 3, 4, 5) -BatchSize 100 -BatchPauseSeconds 15 -RequestDelayMilliseconds 350 -MaxAttempts 3
```

```powershell
& $py src/rag_anais/audit_corpus.py --manifest (Join-Path $corpusRoot 'controle/manifesto.csv')
```

Confira se `ready_for_text_extraction` é verdadeiro em `artifacts/corpus_audit.json`. Depois extraia as páginas e divida o texto em fragmentos.

```powershell
& $py src/rag_anais/extract_corpus.py --inventory artifacts/corpus_inventory.csv --batch-size 250
& $py src/rag_anais/segment_corpus.py --pages artifacts/corpus_pages.csv --documents artifacts/corpus_documents.csv --batch-size 250 --target 450 --maximum 520 --minimum 120 --overlap 75
```

## 3. Gerar os embeddings

Baixe a revisão do BGE-M3 usada pelo sistema e confira se `above_configured_max` é zero em `artifacts/embedding_token_audit.json` antes de gerar os vetores.

```powershell
$bgeRevision = '5617a9f61b028005a4858fdac845db406aefb181'
& $py -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-m3', revision='$bgeRevision', cache_dir='models/huggingface')"
& $py src/rag_anais/audit_embedding_tokens.py --chunks artifacts/corpus_chunks.csv --output artifacts/embedding_token_audit.json --log logs/embedding_token_audit.log --cache-dir models/huggingface --revision $bgeRevision --max-sequence-length 1024
```

```powershell
& $py src/rag_anais/generate_corpus_embeddings.py --chunks artifacts/corpus_chunks.csv --documents artifacts/corpus_documents.csv --revision $bgeRevision --checkpoint-size 32 --encode-batch-size 8 --max-sequence-length 1024
```

## 4. Carregar o PostgreSQL e montar o grafo

Inicie o banco e aguarde a verificação de disponibilidade.

```powershell
docker compose up -d --wait postgres
```

Copie os CSVs gerados e aplique os scripts SQL na ordem indicada.

```powershell
$csvFiles = @('corpus_documents', 'corpus_pages', 'corpus_chunks', 'corpus_embedding_model', 'corpus_embeddings')
foreach ($name in $csvFiles) {
    docker compose cp "artifacts/$name.csv" "postgres:/tmp/$name.csv"
}
$steps = @(
    '003_corpus_schema.sql', '004_import_extracted_corpus.sql',
    '005_chunks_schema.sql', '007_import_corpus_chunks.sql',
    '008_embeddings_schema.sql', '010_import_corpus_embeddings.sql',
    '011_retrieval_evaluation_schema.sql', '012_generated_answers_schema.sql',
    '013_generation_evaluation_schema.sql', '015_knowledge_graph_schema.sql',
    '016_query_routing_schema.sql', '017_provenance_integrity.sql'
)
foreach ($step in $steps) {
    Get-Content -LiteralPath "sql/$step" -Raw -Encoding utf8 |
        docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U rag_user -d rag_anais
}
```

```powershell
$ragPassword = (& $py -c "from dotenv import dotenv_values; print(dotenv_values('.env')['POSTGRES_PASSWORD'])")
$env:DATABASE_URL = 'postgresql://rag_user:{0}@127.0.0.1:25432/rag_anais' -f ([uri]::EscapeDataString($ragPassword))
Remove-Variable ragPassword
& $py scripts/build_knowledge_graph.py --write
```

## 5. Executar a aplicação

Com o Ollama em execução, baixe o modelo e inicie a interface. O experimento usou o digest `365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1`. Confira o digest local para comparar versões.

```powershell
ollama pull llama3:latest
$models = (Invoke-RestMethod 'http://127.0.0.1:11434/api/tags').models
$models | Where-Object name -eq 'llama3:latest' | Select-Object name,digest
.\scripts\start_web.ps1
```

Abra `http://127.0.0.1:8765`. Para verificar o serviço em outro terminal, use `Invoke-RestMethod http://127.0.0.1:8765/api/health`. O protocolo reconstrói a aplicação e o índice. As métricas históricas da monografia dependem também dos julgamentos humanos originais.
