"""The colours of the documents made by the program (Excel reports and PDF).

They are the same for everybody, whatever the colours chosen for the interface: a document is read by others.
"""

NIGHT = '0B3B20'      # background of the title band, the green of the program
HEADER = '15502C'     # headings of a table
LEAF = 'F5ECDF'       # text of the headings, accents on the dark band
RULE = '3E9A5C'       # lines under the headings and above the totals
GOLD = 'F0D5A3'       # key figures on the dark band
MUTED = 'C2D2C2'      # secondary text on the dark band
INK = '14231A'        # text on white
GREY = '56655A'       # secondary text on white
LINE = 'E0D4C0'       # thin lines between rows
STRIPE = 'FBF7F0'     # every second row
TOTAL = 'EFE6D6'      # total rows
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
