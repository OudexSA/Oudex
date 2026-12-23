# Modèles de facture

Un modèle est fait de deux fichiers qui se suivent :

- un classeur Excel (`.xlsx`) avec l'en-tête, les coordonnées bancaires et la mise en page ;
- une description (`.json`) qui dit dans quelles cellules écrire.

Le programme lit d'abord ce dossier `templates`, puis le vôtre :
`%APPDATA%\Oudex\templates`, ou `%APPDATA%\TradeManagerPro\templates` sur les postes installés sous l'ancien nom.
Le bouton **Paramètres → Mes modèles de facture** ouvre ce dossier.
Un modèle de votre dossier remplace celui du programme qui a le même `code`, et il survit aux mises à jour.

## Quel modèle est utilisé ?

1. Le modèle choisi dans la fiche de la société, sauf s'il porte l'en-tête d'une autre société.
2. Sinon, le modèle à l'en-tête de la société, reconnue par son nom (`companies`) ou son NIF (`tax_ids`).
3. Sinon, le modèle `STANDARD`, rempli avec la fiche de la société (nom, adresse, NIF, RC, banque) et son logo.

La fiche de la société affiche le modèle qui sera réellement utilisé, et la raison pour laquelle un fichier est ignoré.

## Ajouter le modèle d'une société

1. Copiez `Template_Standard.xlsx` et `Template_Standard.json` dans votre dossier et donnez-leur un nouveau nom.
2. Dans Excel, mettez l'en-tête, les couleurs et les coordonnées bancaires de la société.
3. Dans le fichier `.json`, changez `code` et `workbook`, puis ajoutez le nom et le NIF de la société :

   ```json
   "code": "ATLAS",
   "workbook": "Template_Atlas.xlsx",
   "companies": ["ATLAS EXPORT"],
   "tax_ids": ["01234567"],
   ```

4. Si vous avez déplacé des cellules, corrigez leurs adresses dans `cells`, `lines` et `total`.
5. Ouvrez la fiche de la société pour vérifier le modèle retenu, puis exportez une facture.

## La description

| Clé | Rôle |
| --- | --- |
| `code` | Nom court du modèle, affiché dans la fiche de la société |
| `aliases` | Anciens codes encore acceptés |
| `companies`, `tax_ids` | Société dont le modèle porte l'en-tête. Sans ces clés, le modèle peut servir à toutes |
| `workbook`, `sheet` | Classeur et feuille à remplir |
| `cells` | Cellule → texte à écrire, par exemple `"G13": "Date : {date}"` |
| `lines` | Première et dernière ligne du tableau (`first_row`, `last_row`) et colonne de `description`, `unit`, `quantity`, `unit_price` et `amount` |
| `total`, `total_label` | Cellule du total, et cellule de son libellé |
| `currency_cells` | Cellules où « Euro » est remplacé par la devise de la facture |
| `designation` | Désignation imprimée sur la première ligne, à la place de celle de la facture |
| `lump_sum_designation` | La même chose pour une avance ou un forfait |
| `default_object` | Objet imprimé quand la facture n'en a pas |
| `fixed_texts` | Textes à écrire tels quels |
| `centered` | Cellules à centrer |
| `logo` | Place du logo de la société : `cell`, `width` et `height` en points, `align` |

Informations utilisables dans `cells` :

`number`, `date`, `object`, `trailer`, `currency`, `recipient_name`, `recipient_address_1`, `recipient_address_2`,
`recipient_city`, `recipient_tax_id`, `company_name`, `company_address`, `company_tax_id`, `company_register`,
`bank_heading`, `bank_name`, `bank_account`, `bank_swift`.

- Un texte dont les informations sont vides n'est pas écrit : `"NIF : {recipient_tax_id}"` disparaît si le client n'a pas de NIF.
- Une partie entre crochets est facultative : `"[NIF : {company_tax_id}][  -  RC : {company_register}]"`.
- Une plage telle que `"C20:F20"` est fusionnée quand le texte a besoin de plusieurs lignes.
- S'il y a plus de lignes de facture que de lignes dans le tableau, le programme en ajoute et décale la suite.

Avec Microsoft Excel, le PDF est identique au classeur. Sans Excel, le classeur est rempli quand même,
mais le PDF a une présentation simplifiée.
