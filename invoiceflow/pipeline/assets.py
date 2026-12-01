"""Étape 6 : les fonctions de core/ enchaînées en 5 assets Dagster.

inbox_files -> ocr_results -> extracted_invoices -> validated_invoices -> invoices_table
Dagster ne contient aucune logique métier : il orchestre, journalise et publie des métadonnées.
"""
import shutil
import time
from pathlib import Path

import pandas as pd
from dagster import AssetExecutionContext, MetadataValue, asset

from invoiceflow.config import settings
from invoiceflow.core.extract import extract_invoice
from invoiceflow.core.ocr import ocr_pdf
from invoiceflow.core.schema import Invoice
from invoiceflow.core.storage import save_results
from invoiceflow.core.validate import standardize, validate
from invoiceflow.pipeline.resources import OllamaResource, PostgresResource

GROUP = 'invoices'


def _move_with_retry(src: Path, dst: Path, context: AssetExecutionContext,
                     attempts: int = 5, delay_s: float = 1.0) -> bool:
    """Déplace un PDF ; relançable (fichier déjà déplacé) et tolérant aux verrous Windows."""
    if not src.exists():
        return True  # déjà déplacé lors d'un run précédent
    for _ in range(attempts):
        try:
            shutil.move(str(src), str(dst))
            return True
        except PermissionError:  # fichier ouvert ailleurs (lecteur PDF, antivirus...)
            time.sleep(delay_s)
    context.log.warning(f'{src.name} verrouillé, laissé dans {src.parent} (données déjà en base)')
    return False


@asset(group_name=GROUP, description='PDF présents dans le dossier d entrée')
def inbox_files(context: AssetExecutionContext) -> list[str]:
    files = sorted(str(p) for p in Path(settings.inbox_dir).glob('*.pdf'))
    context.add_output_metadata({'count': len(files)})
    return files


@asset(group_name=GROUP, description='Texte de chaque PDF (pdftotext, ou Tesseract si scanné)')
def ocr_results(context: AssetExecutionContext, inbox_files: list[str]) -> list[dict]:
    results = []
    for path in inbox_files:
        r = ocr_pdf(Path(path))
        results.append({'file_name': Path(path).name, 'path': path, 'ocr_text': r.text,
                        'ocr_confidence': r.mean_confidence, 'ocr_method': r.method})
    if results:
        df = pd.DataFrame(results)
        context.add_output_metadata({
            'avg_ocr_confidence': round(float(df['ocr_confidence'].mean()), 1),
            'scanned': int((df['ocr_method'] == 'ocr').sum()),
            'native': int((df['ocr_method'] == 'native').sum()),
        })
    return results


@asset(group_name=GROUP, description='Champs extraits par le LLM local (Ollama)')
def extracted_invoices(context: AssetExecutionContext, ocr_results: list[dict],
                       ollama: OllamaResource) -> list[dict]:
    chain = ollama.chain()
    records = []
    for r in ocr_results:
        res = extract_invoice(chain, r['ocr_text'])
        fields = (res.invoice.model_dump(mode='json') if res.invoice
                  else {name: None for name in Invoice.model_fields})
        fields['line_items'] = fields.get('line_items') or []
        records.append({'file_name': r['file_name'], 'path': r['path'],
                        'ocr_confidence': r['ocr_confidence'],
                        'extraction_error': res.error, 'llm_latency_s': res.latency_s,
                        **fields})
        context.log.info(f"{r['file_name']} : {res.latency_s} s, essais = {res.attempts}")
    failed = sum(1 for x in records if x['extraction_error'])
    latencies = [x['llm_latency_s'] for x in records]
    context.add_output_metadata({
        'extracted': len(records) - failed,
        'failed': failed,
        'model': ollama.model,
        'median_latency_s': float(pd.Series(latencies).median()) if latencies else 0.0,
    })
    return records


@asset(group_name=GROUP, description='Factures standardisées, contrôlées et notées')
def validated_invoices(context: AssetExecutionContext, extracted_invoices: list[dict]) -> dict:
    if not extracted_invoices:
        context.add_output_metadata({'count': 0})
        return {'invoices': pd.DataFrame(), 'issues': pd.DataFrame()}
    invoices, issues = validate(standardize(extracted_invoices))
    for issue in issues.itertuples():
        log = context.log.error if issue.severity == 'error' else context.log.warning
        log(f'{issue.file_name} : [{issue.rule}] {issue.message}')
    counts = invoices['status'].value_counts()
    by_rule = issues['rule'].value_counts().to_dict() if not issues.empty else {}
    context.add_output_metadata({
        'count': len(invoices),
        'valid': int(counts.get('valid', 0)),
        'needs_review': int(counts.get('needs_review', 0)),
        'rejected': int(counts.get('rejected', 0)),
        'avg_quality_score': round(float(invoices['quality_score'].mean()), 1),
        'issues_by_rule': MetadataValue.json({k: int(v) for k, v in by_rule.items()}),
    })
    return {'invoices': invoices, 'issues': issues}


@asset(group_name=GROUP, description='Tables PostgreSQL (écriture idempotente) ; PDF déplacés ensuite')
def invoices_table(context: AssetExecutionContext, validated_invoices: dict,
                   postgres: PostgresResource, ollama: OllamaResource) -> None:
    invoices = validated_invoices['invoices']
    if invoices.empty:
        context.log.info('Rien à enregistrer')
        context.add_output_metadata({'rows_written': 0})
        return
    written = save_results(postgres.engine(), context.run_id, ollama.model,
                           invoices, validated_invoices['issues'])
    # On ne vide l'inbox qu'après une écriture réussie : en cas d'échec, les PDF restent à retraiter
    processed = Path(settings.processed_dir)
    processed.mkdir(parents=True, exist_ok=True)
    moved, skipped = 0, []
    for path in invoices['path']:
        if _move_with_retry(Path(path), processed / Path(path).name, context):
            moved += 1
        else:
            skipped.append(Path(path).name)
    context.add_output_metadata({'rows_written': written, 'pdf_moved': moved,
                                 'pdf_not_moved': MetadataValue.json(skipped)})
