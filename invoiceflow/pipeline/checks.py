"""Contrôles qualité visibles dans l'interface Dagster (onglet Checks de l'asset)."""
from dagster import AssetCheckResult, AssetCheckSeverity, asset_check

from invoiceflow.pipeline.assets import validated_invoices

MIN_EXTRACTION_RATE = 0.9
MAX_REJECTED_SHARE = 0.2


@asset_check(asset=validated_invoices, description=f'Au moins {MIN_EXTRACTION_RATE:.0%} d extractions réussies')
def extraction_success_rate(validated_invoices: dict) -> AssetCheckResult:
    df = validated_invoices['invoices']
    rate = float(df['extraction_error'].isna().mean()) if len(df) else 1.0
    return AssetCheckResult(passed=rate >= MIN_EXTRACTION_RATE, severity=AssetCheckSeverity.WARN,
                            metadata={'success_rate': rate})


@asset_check(asset=validated_invoices, description=f'Au plus {MAX_REJECTED_SHARE:.0%} de factures rejetées')
def rejected_share(validated_invoices: dict) -> AssetCheckResult:
    df = validated_invoices['invoices']
    share = float((df['status'] == 'rejected').mean()) if len(df) else 0.0
    return AssetCheckResult(passed=share <= MAX_REJECTED_SHARE, severity=AssetCheckSeverity.WARN,
                            metadata={'rejected_share': share})
