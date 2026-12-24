"""The colours of the interface, for the documents made by the program (Excel reports and PDF)."""

NIGHT = '111C32'      # background of the title band, as the cards of the dashboard
HEADER = '172338'     # headings of a table
SKY = '38BDF8'        # text of the headings, accents
GOLD = 'FFD336'       # key figures on the dark band
MUTED = 'A7B4C8'      # secondary text on the dark band
INK = '172338'        # text on white
GREY = '6B7A99'       # secondary text on white
LINE = 'DDE6F5'       # thin lines between rows
STRIPE = 'F5F8FD'     # every second row
TOTAL = 'E3F4FD'      # total rows
GREEN, GREEN_BACK = '047857', 'D9F7EB'
AMBER, AMBER_BACK = '9A5B00', 'FFF3C9'
RED, RED_BACK = 'C62828', 'FDE3E3'

_DONE = {'payée', 'payee', 'soldée', 'soldee', 'clôturé', 'cloturé', 'clôturée', 'complet', 'affecté', 'règlement direct facture', 'terminé', 'créditeur', 'à jour',
         'complete', 'completo', 'مكتمل', 'oui', 'yes', 'sí', 'نعم'}
_PARTLY = {'partielle', 'partiel', 'partiellement payée', 'à facturer', 'à liquider', 'à dédouaner', 'acompte partiellement affecté', 'liquidation non facturée', 'avance affectée', 'à vérifier'}
_OPEN = {'non payée', 'non payee', 'impayée', 'incomplet', 'non soldée', 'non affecté', 'à encaisser', 'ouvert', 'ouverte',
         'incomplete', 'incompleto', 'غير مكتمل', 'non', 'no', 'لا'}


def tone(value: object) -> str:
    """'good', 'part', 'bad' or '' for the text of a status."""
    text = str(value or '').strip().casefold()
    return 'good' if text in _DONE else 'part' if text in _PARTLY else 'bad' if text in _OPEN else ''


TONES = {'good': (GREEN, GREEN_BACK), 'part': (AMBER, AMBER_BACK), 'bad': (RED, RED_BACK)}
