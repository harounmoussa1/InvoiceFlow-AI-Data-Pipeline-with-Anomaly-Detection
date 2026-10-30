"""Étape 3 : texte OCR -> objet Invoice typé, via un LLM local (Ollama) et LangChain.

Le LLM extrait, il ne calcule pas : les contrôles arithmétiques sont faits à l'étape 4.
"""
import time
from dataclasses import dataclass
from typing import Optional

from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama

from invoiceflow.core.schema import Invoice

# Attention : pas d'accolades dans ce texte, ChatPromptTemplate les prendrait pour des variables.
# La table de correspondances est décisive pour un petit modèle : sans elle, qwen2.5:3b
# laisse la plupart des champs à null (23 % de champs justes contre 98 % sur un échantillon).
SYSTEM = (
    "Tu extrais les champs d'une facture à partir de texte OCR bruité. "
    "Recopie les valeurs telles qu'elles apparaissent ; ne calcule et n'invente rien. "
    "Montants : nombres avec un point décimal, sans espace ni devise, en gardant les 3 décimales "
    "(1285 .146 devient 1285.146 ; 443,299 devient 443.299). "
    "Dates au format AAAA-MM-JJ. Taux de TVA en décimal (19 % devient 0.19). "
    "Un champ vraiment absent vaut null. "
    "Correspondances : invoice_number = valeur après « FACTURE N° » ; invoice_date = « Date » ; "
    "due_date = « Échéance » ; vendor_name = première ligne (le fournisseur) ; "
    "vendor_tax_id = « Matricule fiscal » ; customer_name = « Client » ; "
    "currency = devise des montants (ex. TND) ; subtotal = « Total HT » ; "
    "tax_rate = taux après « TVA » ; tax_amount = montant de la TVA ; total = « Total TTC » ; "
    "line_items = chaque ligne du tableau (désignation, quantité, prix unitaire, montant). "
    "Remplis TOUS les champs présents dans le texte."
)

PROMPT = ChatPromptTemplate.from_messages([
    ('system', SYSTEM),
    ('human', 'Texte OCR de la facture :\n\n{ocr_text}'),
])


@dataclass
class ExtractionResult:
    invoice: Optional[Invoice]
    error: Optional[str]
    latency_s: float
    attempts: int


def build_chain(model: str, base_url: str, num_ctx: int = 4096):
    llm = ChatOllama(model=model, base_url=base_url, temperature=0, num_ctx=num_ctx)
    return PROMPT | llm.with_structured_output(Invoice, method='json_schema')


def extract_invoice(chain, ocr_text: str, max_attempts: int = 2) -> ExtractionResult:
    start, last_error = time.perf_counter(), None
    for attempt in range(1, max_attempts + 1):
        try:
            invoice = chain.invoke({'ocr_text': ocr_text})
            if invoice is None:
                raise ValueError('réponse vide du modèle')
            return ExtractionResult(invoice, None, round(time.perf_counter() - start, 2), attempt)
        except Exception as exc:  # JSON invalide, timeout, validation Pydantic
            last_error = f'{type(exc).__name__}: {exc}'[:500]
    return ExtractionResult(None, last_error, round(time.perf_counter() - start, 2), max_attempts)
