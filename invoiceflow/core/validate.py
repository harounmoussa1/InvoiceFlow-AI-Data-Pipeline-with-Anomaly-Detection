"""Étape 4 : standardisation, règles de validation et score qualité.

Les règles vivent dans un registre (RULES) : ajouter une règle = ajouter une ligne.
Statut : rejected s'il y a au moins une erreur, needs_review s'il y a au moins un
avertissement, valid sinon. Score qualité = 100 - 25 par erreur - 10 par avertissement (min 0).
"""
import numpy as np
import pandas as pd

ALLOWED_VAT = {0.19, 0.13, 0.07}  # taux tunisiens en vigueur : à vérifier et tenir à jour
TOL = 0.01                        # tolérance d'arrondi, en dinars
MIN_OCR_CONFIDENCE = 70
REQUIRED = ['invoice_number', 'invoice_date', 'vendor_name', 'total']
TEXT_COLS = ['invoice_number', 'vendor_name', 'customer_name', 'currency', 'vendor_tax_id']
NUM_COLS = ['subtotal', 'tax_rate', 'tax_amount', 'total', 'ocr_confidence', 'llm_latency_s']
ERROR_PENALTY, WARNING_PENALTY = 25, 10


def _lines_sum(items) -> float:
    if not isinstance(items, list) or not items:
        return np.nan
    return round(sum(float(i['amount']) for i in items), 3)


def _bad_line_arithmetic(items) -> bool:
    """Au moins une ligne où quantité x prix unitaire ne donne pas le montant."""
    if not isinstance(items, list):
        return False
    return any(abs(float(i['quantity']) * float(i['unit_price']) - float(i['amount'])) > TOL
               for i in items)


def standardize(records: list[dict]) -> pd.DataFrame:
    """Formats unifiés : textes nettoyés, dates et nombres typés, taux en décimal."""
    df = pd.DataFrame(records)
    for col in TEXT_COLS:
        df[col] = (df[col].astype('string').str.strip()
                   .str.replace(r'\s+', ' ', regex=True)
                   .replace('', pd.NA))
    df['invoice_number'] = df['invoice_number'].str.upper()
    df['currency'] = df['currency'].str.upper()
    # Clé de comparaison pour les doublons ; le nom affiché, lui, reste tel qu'extrait
    df['vendor_key'] = df['vendor_name'].str.casefold()
    for col in ['invoice_date', 'due_date']:
        df[col] = pd.to_datetime(df[col], errors='coerce')
    for col in NUM_COLS:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    # Un taux écrit en pourcentage (19 au lieu de 0.19) est ramené en décimal
    df['tax_rate'] = df['tax_rate'].where(df['tax_rate'] <= 1, df['tax_rate'] / 100)
    df['line_items'] = df['line_items'].apply(lambda x: x if isinstance(x, list) else [])
    df['lines_sum'] = df['line_items'].apply(_lines_sum).astype(float)
    return df


# (code, sévérité, message, fonction qui renvoie le masque des factures en défaut)
RULES = [
    ('extraction_failed', 'error', "Le LLM n'a pas renvoyé de JSON valide",
     lambda d: d['extraction_error'].notna()),
    ('missing_required', 'error', 'Champ obligatoire manquant',
     lambda d: d[REQUIRED].isna().any(axis=1)),
    ('total_mismatch', 'error', 'Total TTC différent de HT + TVA',
     lambda d: (d['total'] - d['subtotal'] - d['tax_amount']).abs() > TOL),
    ('duplicate', 'error', 'Facture en double (fournisseur + numéro)',
     lambda d: d['invoice_number'].notna() & d.duplicated(['vendor_key', 'invoice_number'])),
    ('tax_mismatch', 'warning', 'TVA différente de HT x taux',
     lambda d: (d['tax_amount'] - d['subtotal'] * d['tax_rate']).abs() > TOL),
    ('unknown_vat_rate', 'warning', 'Taux de TVA non autorisé',
     lambda d: d['tax_rate'].notna() & ~d['tax_rate'].round(2).isin(ALLOWED_VAT)),
    ('lines_mismatch', 'warning', 'Somme des lignes différente du HT',
     lambda d: (d['lines_sum'] - d['subtotal']).abs() > TOL),
    ('line_arithmetic', 'warning', 'Ligne où quantité x prix unitaire ≠ montant',
     lambda d: d['line_items'].apply(_bad_line_arithmetic)),
    ('due_before_issue', 'warning', 'Échéance antérieure à la date de facture',
     lambda d: d['due_date'] < d['invoice_date']),
    ('future_date', 'warning', 'Date de facture dans le futur',
     lambda d: d['invoice_date'] > pd.Timestamp.today().normalize()),
    ('low_ocr_confidence', 'warning', f'Confiance OCR inférieure à {MIN_OCR_CONFIDENCE}',
     lambda d: d['ocr_confidence'] < MIN_OCR_CONFIDENCE),
]


def validate(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Applique les règles ; renvoie (factures avec statut et score, anomalies une par ligne)."""
    issues = []
    for code, severity, message, rule in RULES:
        # Une comparaison avec une valeur manquante ne déclenche pas la règle
        mask = rule(df).astype('boolean').fillna(False).to_numpy(dtype=bool)
        for name in df.loc[mask, 'file_name']:
            issues.append({'file_name': name, 'rule': code, 'severity': severity, 'message': message})
    issues_df = pd.DataFrame(issues, columns=['file_name', 'rule', 'severity', 'message'])

    out = df.copy()
    for sev in ['error', 'warning']:
        counts = issues_df.loc[issues_df['severity'] == sev, 'file_name'].value_counts()
        out[sev] = out['file_name'].map(counts).fillna(0).astype(int)
    out['status'] = np.select([out['error'] > 0, out['warning'] > 0],
                              ['rejected', 'needs_review'], default='valid')
    out['quality_score'] = (100 - ERROR_PENALTY * out['error']
                            - WARNING_PENALTY * out['warning']).clip(lower=0)
    return out, issues_df
