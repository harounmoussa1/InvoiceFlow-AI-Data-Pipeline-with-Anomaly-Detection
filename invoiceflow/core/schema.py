"""Le contrat de données : ce que le LLM doit renvoyer. Les descriptions guident le modèle."""
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    quantity: float
    unit_price: float
    amount: float


class Invoice(BaseModel):
    invoice_number: Optional[str] = Field(None, description='Numéro de facture, ex. FAC-2026-0001')
    invoice_date: Optional[date] = Field(None, description='Date de facture, format AAAA-MM-JJ')
    due_date: Optional[date] = Field(None, description="Date d'échéance, format AAAA-MM-JJ")
    vendor_name: Optional[str] = Field(None, description='Nom du fournisseur (émetteur, en haut de la facture)')
    vendor_tax_id: Optional[str] = Field(None, description='Matricule fiscal du fournisseur')
    customer_name: Optional[str] = Field(None, description='Nom du client')
    currency: Optional[str] = Field(None, description='Code ISO 4217, ex. TND')
    subtotal: Optional[float] = Field(None, description='Total HT')
    tax_rate: Optional[float] = Field(None, description='Taux de TVA en décimal, ex. 0.19')
    tax_amount: Optional[float] = Field(None, description='Montant de TVA')
    total: Optional[float] = Field(None, description='Total TTC')
    # Sans valeur par défaut : le champ devient obligatoire dans le schéma JSON envoyé à Ollama.
    # Facultatif, qwen2.5:3b l'omettait sur 70 % des factures.
    line_items: list[LineItem] = Field(description='Toutes les lignes du tableau de la facture, dans l ordre')
