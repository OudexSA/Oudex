"""The colours of the documents made by the program (Excel reports and PDF).

They are the same for everybody, whatever the colours chosen for the interface: a document is read by others.
"""

NIGHT = '1F3D2C'      # background of the title band, the green of the program
HEADER = '2A5A3E'     # headings of a table
LEAF = 'A6E3B5'       # text of the headings, accents on the dark band
RULE = '3F9A5F'       # lines under the headings and above the totals
GOLD = 'F0C070'       # key figures on the dark band
MUTED = 'B9CDBF'      # secondary text on the dark band
INK = '17251D'        # text on white
GREY = '5A6B60'       # secondary text on white
LINE = 'D5DFCC'       # thin lines between rows
STRIPE = 'F5F8F0'     # every second row
TOTAL = 'E2F0E0'      # total rows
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
