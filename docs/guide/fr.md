document_title: Oudex – Guide de l’utilisateur
running_head: Oudex – Guide de l’utilisateur
running_foot: Version {version}
contents: Sommaire
chapter: Chapitre
figure: Figure
see: chapitre {number}, « {title} », page {page}
note: Remarque
important: Important
caution: Attention
tip: Conseil
cover_kind: Documentation produit
cover_title: Guide de l’utilisateur
cover_subtitle: Expéditions, dédouanement, liquidations, factures, paiements et documents d’une société d’export
cover_product: Produit
cover_product_value: Oudex pour Windows, version {version}
cover_edition: Édition
cover_edition_value: Décembre 2026, français
cover_reader: Public
cover_reader_value: Exploitation, facturation et comptabilité ; responsable de l’ordinateur
cover_system: Système
cover_system_value: Windows 10 version 1809 ou ultérieure, 64 bits
cover_licence: Licence
cover_licence_value: Logiciel libre, GNU General Public License version 3
---
# {#about} À propos de ce guide

Ce guide explique comment utiliser Oudex, de l’installation à la clôture d’un dossier commercial. Les procédures sont numérotées ; suivez les étapes dans l’ordre. Chaque procédure se termine par le résultat attendu.

## Par où commencer

| Votre rôle | À lire en premier |
| Nouvel utilisateur, tous rôles | {ref:start} |
| Exploitation et logistique | {ref:shipments} et {ref:customs} |
| Facturation | {ref:liquidations} et {ref:invoices} |
| Comptabilité et recouvrement | {ref:payments} et {ref:debts} |
| Responsable de l’ordinateur | {ref:data} et {ref:updates} |
| Un message d’erreur est affiché | {ref:trouble} |

## Comment Oudex suit un dossier

Chaque remorque suit la même chaîne. Les données saisies à une étape servent à la suivante : saisissez les étapes dans l’ordre et corrigez une erreur là où elle a été faite, pas plus loin.

@flow Référentiels | Expédition | Dédouanement | Liquidation | Facture | Paiement

| Étape | Ce qui est enregistré | Ce que cela alimente |
| Référentiels | Sociétés, clients, partenaires, fournisseurs, transporteurs et listes | Les choix proposés dans les formulaires |
| Expédition | Remorque, destinataire, marchandise, poids | Tout ce qui suit |
| Dédouanement | Facture du transitaire | Les frais de douane de la liquidation |
| Liquidation | Ventes, remise, frais, commission | Le net à facturer |
| Facture | Document adressé au client ou au partenaire | Le montant dû |
| Paiement | Virement bancaire et son affectation | Le reste à payer et les dettes |

## Conventions

| Notation | Signification |
| [[btn_new]] | Un bouton, un champ ou une page, écrit comme à l’écran |
| `errors.log` | Un fichier, un dossier ou une valeur à saisir |
| Numéro dans un cercle ambre | Un repère sur une figure, expliqué sous celle-ci |

> note: Complément utile pour comprendre le comportement du programme.

> important: Condition sans laquelle l’opération échoue ou donne un résultat faux.

> caution: Des données peuvent être remplacées ou supprimées.

> tip: Une façon plus rapide de travailler.

Les sociétés, personnes, numéros et montants visibles dans les figures sont inventés.

# {#start} Prise en main

## Configuration requise

| Élément | Exigence |
| Système | Windows 10 version 1809 ou ultérieure, ou Windows 11, 64 bits |
| Écran | 1366 × 768 ou plus |
| Microsoft Excel | Facultatif. Nécessaire pour une facture PDF identique au modèle de la société |
| Connexion à Internet | Facultative. Sert seulement à chercher les mises à jour |

Oudex fonctionne sur un seul ordinateur, avec une base de données locale. Il n’a pas de comptes d’utilisateurs : toute personne qui ouvre la session Windows peut lire et modifier les données. Protégez la session par un mot de passe.

## Installer le programme

1. Fermez Oudex si une version antérieure est ouverte.
2. Lancez `Oudex_Setup_{version}.exe`.
3. Choisissez la langue de l’installateur et suivez les instructions.
4. Démarrez Oudex depuis le menu Démarrer.

**Résultat :** la fenêtre principale s’ouvre sur le tableau de bord. Si Oudex était déjà installé, les données existantes sont conservées et apparaissent aussitôt.

> important: Si l’installateur signale une version interne préparée pour une société, répondez Non et demandez l’installateur interne. La version publique ne contient pas les modèles de facture de vos sociétés.

## La fenêtre principale

![main_window] Fenêtre principale, page des expéditions
(1) [[nav_save]] et [[nav_referentials]]. Les formulaires ont leur propre bouton ; celui-ci n’agit que si un formulaire est actif.
(2) Recherche. Filtre les lignes de la page ouverte.
(3) Les pages de travail, dans l’ordre du processus.
(4) Langue de l’interface, et ce guide.
(5) [[nav_admin]] : sauvegardes, transferts, dossiers et mises à jour.
(6) Actions de la page.
(7) Filtres. Ils s’ajoutent à la recherche.
(8) Liste. Les totaux affichés au-dessus suivent les filtres.

## Choisir la langue

1. Cliquez sur le bouton de langue, en bas du menu latéral.
2. Choisissez français, anglais, espagnol ou arabe.

**Résultat :** l’interface change aussitôt et le choix est mémorisé. En arabe, la fenêtre se lit de droite à gauche.

> note: Les rapports, les documents PDF et certains messages de contrôle sont toujours en français. Ce sont les documents échangés avec la banque, le comptable et les clients.

## Choisir les couleurs

1. Ouvrez [[nav_admin]].
2. Sous [[settings_colours]], cliquez sur [[palette_rind]], [[palette_night]], [[palette_morning]] ou [[palette_classic]].

**Résultat :** l’interface change aussitôt et garde ces couleurs au prochain démarrage. [[palette_morning]] est claire, et [[palette_classic]] reprend les couleurs des versions précédentes. Les rapports et les factures ne changent pas.

## Travailler avec les listes

Toutes les pages de données fonctionnent de la même façon.

| Pour… | Faites ceci |
| Ouvrir la fiche complète, en lecture seule | Double-cliquez sur la ligne, ou sélectionnez-la et cliquez sur [[btn_file]] |
| Voir les actions d’une ligne | Clic droit |
| Trier | Cliquez sur le titre de la colonne |
| Changer la largeur d’une colonne | Faites glisser le bord de son titre |
| Lire un texte coupé | Laissez la souris dessus |
| Sélectionner plusieurs lignes (pages avec pièces jointes) | Maintenez `Ctrl` ou `Maj` et cliquez |
| Envoyer les lignes visibles vers Excel | Cliquez sur [[btn_excel]] |
| Recharger la page | Appuyez sur `F5` |

> tip: Filtrez d’abord, exportez ensuite. Le fichier Excel contient exactement les lignes à l’écran et s’ouvre dès qu’il est enregistré.

## Travailler avec les formulaires

1. Cliquez sur [[btn_new]], ou sélectionnez une ligne et cliquez sur [[btn_edit]].
2. Remplissez les champs. Les listes proposent les valeurs des référentiels.
3. Cliquez sur [[btn_save]].

**Résultat :** le formulaire se ferme et l’enregistrement reste sélectionné dans la liste. Si une valeur manque ou n’est pas admise, un message l’indique et le formulaire reste ouvert avec votre saisie.

Les nombres peuvent s’écrire `1234.5`, `1 234,50` ou `1,234.50`. Les dates s’écrivent année-mois-jour, par exemple `2026-03-15`.

# {#dashboard} Tableau de bord

Le tableau de bord résume l’activité de toutes les sociétés. Il est en lecture seule et se met à jour à chaque ouverture.

![dashboard] Tableau de bord
(1) Nombre d’expéditions de chaque société.
(2) Indicateurs financiers, un montant par devise.
(3) Les dix dernières expéditions.
(4) Les dix dernières factures, avec leur statut.

## Indicateurs

| Indicateur | Calcul |
| [[metric_liq_total]] | Somme des montants de liquidation |
| [[metric_liq_net]] | Somme des nets à facturer |
| [[metric_liq_comm]] | Somme des commissions des partenaires |
| [[metric_received_payments]] | Somme des virements saisis |
| [[metric_remaining_to_collect]] | Net à encaisser moins virements enregistrés |

> note: Les montants de devises différentes ne sont jamais additionnés. Un virement non affecté compte ici, mais ne réduit pas la dette d’un client. Les deux totaux peuvent donc différer.

# {#references} Référentiels

Les référentiels sont les sociétés, personnes et listes proposées dans les formulaires. Préparez-les avant la première expédition.

## Nos sociétés

![companies] Référentiels, onglet des sociétés
(1) Un onglet par type de référence.
(2) Créer, modifier ou supprimer une fiche.
(3) Les sociétés qui expédient et facturent.

### Créer une société

1. Ouvrez [[nav_referentials]], puis l’onglet [[partners_tab_companies]].
2. Cliquez sur [[btn_new]].
3. Remplissez le formulaire et cliquez sur [[btn_save]].

![company_form] Fiche d’une société
(1) Identité, imprimée sur les factures. Le nom est obligatoire.
(2) Coordonnées bancaires, imprimées au bas des factures.
(3) Modèle de facture, et celui que le programme utilisera vraiment.
(4) Logo imprimé par le modèle standard.

> important: Vérifiez deux fois les coordonnées bancaires. Elles sont imprimées sur chaque facture, et les clients paient sur ce compte.

### Comment le modèle de facture est choisi

1. Le modèle choisi dans la fiche, s’il appartient à cette société.
2. Sinon, le modèle à en-tête reconnu par le nom ou le numéro fiscal de la société.
3. Sinon, le modèle standard, rempli avec la fiche et son logo.

La ligne sous le champ indique lequel s’applique. Pour ajouter votre propre modèle, ouvrez [[nav_admin]] et cliquez sur [[settings_folder_templates]] : le dossier contient les instructions. Vos modèles sont conservés lors des mises à jour.

## Partenaires et clients

Un **client** achète la marchandise. Un **partenaire commercial** la reçoit en consignation, la vend à des clients finaux et garde une commission. Les deux sont dans la même liste.

![client_form] Fiche d’un client ou d’un partenaire
(1) Nom, obligatoire et unique.
(2) À cocher pour un partenaire. Cela décide où le nom est proposé : une consignation demande un partenaire, une vente directe un client.

## Fournisseurs et transporteurs

- Les **fournisseurs** comprennent les transitaires. Un transitaire doit exister ici avant la saisie de sa facture.
- Les **transporteurs** n’ont qu’un nom, une société et un téléphone.

## Listes

L’onglet [[partners_tab_lists]] contient les listes courtes : villes, devises, modes de paiement, unités, statuts, marques, types de marchandise et autres.

![lists] Listes de configuration, statuts des expéditions

## Supprimer une référence

Une référence supprimée disparaît des choix, mais reste dans les enregistrements qui l’utilisent. Pour la retrouver, créez-la de nouveau avec le même nom : l’ancienne fiche est réactivée.

# {#shipments} Expéditions

Une expédition est une remorque envoyée à une date par une société. Tous les documents suivants s’y rattachent.

![shipments] Page des expéditions
(1) Créer une expédition.
(2) Enregistrer le poids constaté à l’arrivée.
(3) Rapport financier, et état des documents de chaque dossier.
(4) Afficher les dossiers avec ou sans certains documents.
(5) Types de documents déjà joints à la ligne sélectionnée.

## Créer une expédition

**Avant de commencer :** la société et le destinataire existent dans les référentiels.

1. Sur la page [[nav_shipments]], cliquez sur [[btn_new]].
2. Saisissez le numéro d’export, la date et la société.
3. Choisissez le type de destinataire, le destinataire et le mode de vente.
4. Saisissez le camion, la remorque, le plomb et le chauffeur.
5. Saisissez la marchandise, les colis et le poids brut.
6. Cliquez sur [[btn_save]].

![shipment_form] Formulaire d’expédition, informations générales et transport
(1) Numéro d’export, obligatoire et unique parmi les expéditions actives.
(2) Client direct ou partenaire commercial.
(3) Le destinataire, obligatoire. La liste suit le choix ci-dessus.
(4) **Directe** pour une vente à un client, **Consignation** pour une marchandise confiée à un partenaire.
(5) Permet de partager la remorque entre plusieurs clients finaux.
(6) Numéro de remorque. Il relie la douane, la liquidation et la facture.

![shipment_form_goods] Formulaire d’expédition, marchandise
(1) Marchandise, marque et emballage, pris dans les listes.
(2) Colis et poids brut au chargement.
(3) Poids net. La réception le remplit.
(4) Avancement de l’expédition.

> important: Deux expéditions ne peuvent pas avoir la même société, la même date, la même remorque et le même plomb. Une remorque peut resservir à une autre date.

### Partager une remorque entre plusieurs clients finaux

1. Choisissez un partenaire comme destinataire, et le mode de vente **Consignation**.
2. Cochez [[lbl_multi_final_clients_toggle]].
3. Cochez au moins deux clients dans [[lbl_final_clients]].
4. Saisissez le poids net ou le nombre de colis, puis enregistrez.

**Résultat :** une liquidation peut être saisie pour chaque client final, dans la limite des colis et du poids de la remorque. Cette option ne peut plus être retirée dès qu’une liquidation existe.

## Enregistrer la réception

1. Sélectionnez l’expédition et cliquez sur [[btn_reception]].
2. Saisissez le poids constaté par le destinataire et cliquez sur [[btn_validate]].

![reception] Poids de réception

**Résultat :** le poids net et l’heure de réception sont enregistrés, et le statut devient [[status_value_received_partner]]. Les montants de liquidation et de facture qui dépendent du poids sont recalculés.

## Statuts

| Statut | Utilisation |
| [[status_value_loaded]] | La remorque est chargée et n’est pas partie |
| [[status_value_en_route]] | La remorque est sur la route |
| [[status_value_received_partner]] | Le poids à l’arrivée est enregistré |
| [[status_value_unloaded]] | La marchandise est sortie de la remorque |

## Trouver les dossiers incomplets

1. Dans [[ship_docs_filter_title]], choisissez [[ship_docs_without]].
2. Cliquez sur [[btn_pieces]] et cochez les documents à rechercher.

**Résultat :** la liste montre les expéditions qui n’ont aucun des documents cochés. Avec [[ship_docs_with]], elle montre celles qui les ont tous.

[[btn_shipments_status_export]] exporte le même contrôle vers Excel. Un dossier est complet lorsqu’il a une liquidation, une facture de douane, une facture client et un paiement.

# {#customs} Dédouanement

Cette page enregistre les factures des transitaires. Leur montant est déduit dans la liquidation de l’expédition.

![customs] Page du dédouanement
(1) Créer, modifier ou supprimer.
(2) Filtres par société et par client.
(3) Types de pièces jointes de la ligne sélectionnée.
(4) Nombre de lignes visibles. Le total est à l’autre bout de la ligne.
(5) Liste des factures de douane.

## Enregistrer une facture de douane

**Avant de commencer :** l’expédition existe, et le transitaire est dans les fournisseurs.

1. Cliquez sur [[btn_new]].
2. Remplissez le formulaire et cliquez sur [[btn_save]].
3. Joignez la facture du transitaire (voir {ref:attachments}).

![customs_form] Formulaire de dédouanement
(1) Société et client de l’expédition.
(2) Remorque. Avec la société et la date, elle désigne l’expédition.
(3) Le transitaire, choisi parmi les fournisseurs.
(4) Numéro et date de la facture du transitaire.
(5) Montant, supérieur à zéro.

**Résultat :** l’enregistrement est rattaché à l’expédition de la même société et de la même remorque qui précède de plus près la date de facture. Le montant apparaît dans la liquidation de cette expédition.

> important: Une remorque sert plusieurs fois. Si la date est fausse, les frais peuvent aller à un autre voyage. Vérifiez l’expédition dans la fiche complète après l’enregistrement.

# {#liquidations} Liquidations

La liquidation transforme les ventes d’une remorque en net à facturer. Pour une consignation, c’est le compte rendu par le partenaire.

![liquidations] Page des liquidations
(1) PDF de la liquidation sélectionnée.
(2) Synthèse Excel des liquidations visibles.
(3) Détail du calcul dans Excel.
(4) Filtres, dont les liquidations payées et non payées.

## Enregistrer une liquidation

**Avant de commencer :** l’expédition existe, son poids net est connu et la facture de douane est saisie.

1. Cliquez sur [[btn_new]].
2. Choisissez la société, le partenaire ou le client, et la remorque.
3. Cliquez sur [[btn_add_line]] et saisissez chaque vente.
4. Vérifiez la remise, les frais et la commission.
5. Comparez le net avec le document du partenaire.
6. Cliquez sur [[btn_save]].

![liquidation_form] Formulaire de liquidation
(1) Remorque. Elle apporte le poids et les frais de douane.
(2) Taux de remise, 10 % sur une nouvelle liquidation.
(3) Frais déduits avant la commission.
(4) Écart accepté pour rejoindre le document du partenaire.
(5) Montant de liquidation, base de la commission.
(6) Frais de douane, repris de la page du dédouanement.
(7) Net à facturer. Le modifier ajuste le rapprochement.
(8) Lignes de vente. Il en faut au moins une.

![sale_line] Ligne de vente

Le montant d’une ligne est le poids net, ou le nombre de colis s’il n’y a pas de poids, multiplié par le prix unitaire. Le type [[liq_line_deduction]] enregistre un montant à retrancher avant la commission.

## Comment les montants sont calculés

= [[lbl_discount_amount]] = [[lbl_gross_sales]] × [[lbl_discount_rate]]
= [[lbl_base_sale]] = [[lbl_gross_sales]] − [[lbl_discount_amount]] − [[lbl_manual_fees]] + [[lbl_tva_info]]
= [[lbl_commission_amount]] = [[lbl_base_sale]] × [[lbl_commission_rate]]
= [[lbl_net_amount]] = [[lbl_base_sale]] − [[lbl_commission_amount]] − [[lbl_customs]] + [[lbl_other_manual_fees]]

**Exemple.** Vente brute de 20 000,00, remise de 10 %, ni frais ni TVA, commission de 3 % et douane de 4 000,00 :

| Ligne | Calcul | Montant |
| [[lbl_discount_amount]] | 20 000,00 × 10 % | 2 000,00 |
| [[lbl_base_sale]] | 20 000,00 − 2 000,00 | 18 000,00 |
| [[lbl_commission_amount]] | 18 000,00 × 3 % | 540,00 |
| [[lbl_net_amount]] | 18 000,00 − 540,00 − 4 000,00 | 13 460,00 |

> caution: Une nouvelle liquidation commence avec une remise de 10 % et une commission de 3 %. Remplacez-les par les taux convenus avec le partenaire.

## Règles

- Une expédition a une seule liquidation, sauf si elle est partagée entre plusieurs clients finaux.
- Une vente directe demande un client ; une consignation demande un partenaire.
- Une liquidation facturée ou payée ne peut pas être supprimée. Supprimez d’abord le paiement, puis la facture.

# {#invoices} Factures

![invoices] Page des factures
(1) Facture dans Excel, avec le modèle de la société.
(2) Facture en PDF, prête à envoyer.
(3) Filtres, dont le statut de paiement.

## Facturer une liquidation

**Avant de commencer :** la liquidation est enregistrée et vérifiée.

1. Cliquez sur [[btn_new]].
2. Choisissez l’expédition ou la remorque. La société, le client, la devise et la liquidation sont remplis.
3. Cliquez sur [[btn_prefill_shipment]] pour créer les lignes.
4. Vérifiez le numéro de facture, les lignes et le total.
5. Cliquez sur [[btn_save]].

![invoice_form] Formulaire de facture
(1) Numéro de facture, obligatoire et unique dans chaque société.
(2) Facture adressée au client ou au partenaire.
(3) Expédition facturée.
(4) Liquidation qui donne le montant.
(5) Cas particuliers, expliqués plus bas.
(6) TVA et remise appliquées à toute la facture.
(7) Objet, imprimé sur la facture.
(8) Créer les lignes, ou reprendre la liquidation.
(9) Total TTC.

**Résultat :** la facture apparaît dans la liste avec le statut [[status_value_unpaid]].

= [[lbl_total_ttc]] = lignes × (1 − [[lbl_discount_pct]]) × (1 + [[lbl_tva_pct]])

### Options

| Option | Effet |
| [[lbl_multi_ship_invoice]] | Une facture pour plusieurs remorques, ou une avance |
| [[lbl_group_trailer_liquidations]] | Une facture pour plusieurs liquidations d’une remorque ; seulement si elle est adressée à un partenaire |
| [[lbl_keep_link]] | Garde la référence de l’expédition à titre d’information |
| [[lbl_ht_invoice]] | Aucune TVA n’est ajoutée, quel que soit le taux |

### Après une modification de la liquidation

La facture liée suit d’elle-même : sa première ligne est recalculée et les lignes que vous avez ajoutées sont gardées. [[btn_update_from_liq]] et [[btn_recalc_liq]] font la même chose depuis le formulaire.

## Créer une facture d’avance

1. Cliquez sur [[btn_new]] et choisissez la société et le destinataire.
2. Cochez [[lbl_multi_ship_invoice]].
3. Cochez les remorques concernées.
4. Cliquez sur [[btn_add_line]] et saisissez le forfait.
5. Saisissez le numéro de facture et enregistrez.

![advance_invoice] Facture pour plusieurs remorques
(1) Option qui affiche la liste des remorques.
(2) Remorques couvertes par la facture.
(3) Ajouter la ligne de l’avance.

![invoice_line] Ligne d’une avance ; la quantité `ff` signifie forfait

## Exporter et envoyer

1. Sélectionnez la facture.
2. Cliquez sur [[btn_invoice_pdf]] ou [[btn_invoice_excel]].
3. Choisissez le dossier. Le programme le retient.

!![printed_invoice] Facture faite avec le modèle standard || [printed_liquidation] PDF de la liquidation

> note: Sans Microsoft Excel, le PDF a une mise en page simplifiée et le programme le signale. Les montants sont les mêmes.

## Statuts

Le statut suit les paiements : [[status_value_unpaid]], [[status_value_partial]] ou [[status_value_paid]]. Une facture qui a un paiement ne peut pas être supprimée et sa devise ne peut pas changer.

# {#payments} Paiements

Un paiement est un virement bancaire reçu. Son affectation indique quelles factures il règle.

![payments] Page des paiements
(1) Corriger un acompte enregistré sur une facture groupée.
(2) Rapport pour le comptable.
(3) Filtres par société, payeur et client.

## Choisir le type de paiement

| Type | Quand l’utiliser |
| [[payment_kind_single]] | Le virement règle une facture, en totalité ou en partie |
| [[payment_kind_multi]] | Le virement est partagé entre plusieurs factures ou remorques |
| [[payment_kind_unassigned]] | Le virement est reçu, et sa facture n’existe pas ou n’est pas connue |

## Enregistrer le paiement d’une facture

1. Cliquez sur [[btn_new]] et choisissez [[payment_kind_single]].
2. Choisissez la société, le payeur et la facture.
3. Saisissez la date, le montant envoyé et les frais de virement.
4. Vérifiez le montant reçu par la banque, puis enregistrez.
5. Joignez le reçu de virement.

![payment_single] Paiement d’une facture
(1) Type de paiement.
(2) Le payeur est un client ou un partenaire.
(3) Facture, avec son reste dû.
(4) Montant envoyé par le payeur. C’est lui qui règle la facture.
(5) Frais retenus par les banques.
(6) Montant crédité sur votre compte.

**Résultat :** le reste dû et le statut de la facture sont mis à jour.

> important: La facture est réglée par le montant envoyé, pas par le montant reçu. Les frais sont enregistrés à part : ils ne sont donc pas réclamés au client.

## Partager un virement entre plusieurs factures

1. Cliquez sur [[btn_new]] et choisissez [[payment_kind_multi]].
2. Choisissez la société et le payeur, puis saisissez le montant.
3. Cochez les factures réglées par le virement.
4. Cliquez sur [[btn_prefill]], ou saisissez la part de chaque facture.
5. Vérifiez que le total affecté est égal au paiement, puis enregistrez.

![payment_multiple] Virement partagé entre plusieurs factures
(1) Type de paiement.
(2) Partage le montant en proportion des restes dus.
(3) Factures du payeur, avec le reste dû et le montant affecté.
(4) Remorques sans facture, pour un acompte.
(5) Total affecté, comparé au paiement.

| Contrôle | Règle |
| Part d’une facture | Pas plus que son reste dû |
| Total des parts | Pas plus que le paiement ; un écart de 3 au plus est accepté |
| Devise | La même pour le paiement et les factures |

## Affecter un virement déjà reçu

1. Sélectionnez le virement non affecté et cliquez sur [[btn_edit]].
2. Changez le type en [[payment_kind_single]] ou [[payment_kind_multi]].
3. Choisissez la ou les factures, puis enregistrez.

## Réparer un acompte groupé

Utilisez [[btn_repair_advance]] lorsque des paiements ont été enregistrés sur une facture groupée et que les factures détaillées des mêmes remorques ont été faites ensuite. Le programme montre les paiements et les factures concernés, demande confirmation, puis partage les paiements en proportion.

> caution: Créez une sauvegarde avant cette opération (voir {ref:data}).

## Rapport comptable

1. Cliquez sur [[btn_accounting_report]].
2. Choisissez la société, le client et la période.
3. Cliquez sur [[btn_export]].

![accounting_report] Paramètres du rapport comptable

Le rapport Excel donne le montant envoyé, les frais, le montant reçu et la remorque. Il propose le compte 411 pour un paiement avec facture et 4191 pour une avance. Faites confirmer ces comptes par votre comptable.

# {#debts} Dettes

## Dettes clients

Cette page compare ce que doit chaque client ou partenaire à ce qui a été payé. Elle est calculée à partir des liquidations, des factures et des paiements, et ne se modifie pas.

![client_debts] Dettes clients
(1) Filtres par société et par client.
(2) Une ligne par liquidation, avec les montants facturé, payé et restant.

| Statut | Signification |
| [[status_value_not_invoiced]] | La liquidation n’a pas encore de facture |
| [[status_value_open]] | Il reste un montant à payer |
| [[status_value_settled]] | Payée. Un reste de 3 au plus est accepté |

### Connaître le vrai solde

Un client peut avoir envoyé de l’argent qui n’est encore affecté à aucune remorque. Deux documents en tiennent compte :

- [[btn_client_balances]] crée un classeur Excel : pour chaque client, le reste par ancienneté, les montants reçus à déduire et le solde réel. La deuxième feuille liste les remorques à suivre, de la plus ancienne à la plus récente.
- [[btn_client_statement]] crée un PDF à envoyer au client de la ligne sélectionnée.

= Solde réel = reste sur les remorques − montants reçus non affectés

> tip: Affectez d’abord les virements en attente : le relevé est alors plus clair pour le client.

## Vue partenaire

La page [[nav_partner_view]] montre la saison du côté du partenaire, pour toutes les sociétés à la fois. Chaque onglet répond à une question :

- [[pv_tab_received]] : les remorques que le partenaire a reçues, par société.
- [[pv_tab_sold]] : ce qu’il a vendu, par client, avec sa commission et le prix moyen au kilo.
- [[pv_tab_to_pay]] : ce qu’il doit encore transférer, avances comprises.
- [[pv_tab_to_collect]] : ce que ses clients n’ont pas encore payé.
- [[pv_tab_customs]] : la douane de chaque remorque, et qui l’a payée.
- [[pv_tab_movements]] : tout l’argent reçu, versé ou rendu.

![partner_view] Vue partenaire
(1) La question : reçu, vendu, à payer, à encaisser.
(2) Les totaux, ou le détail par remorque.
(3) Enregistrer ce qu’un client a payé.

Double-cliquez sur une société ou un client pour voir ses remorques. [[btn_partner_statement]] imprime l’état de l’onglet, [[btn_partner_report]] réunit tous les onglets dans un classeur Excel. Les deux suivent les filtres choisis.

### Enregistrer l’argent du partenaire

1. Sélectionnez une remorque, ou aucune pour une avance.
2. Cliquez sur [[pv_kind_receipt]], [[pv_kind_company]], [[pv_kind_refund]] ou [[pv_kind_customs]].
3. Saisissez le montant réellement transféré, même s’il est différent du montant attendu.
4. Enregistrez.

Une avance d’un client règle ses ventes les plus anciennes. Un montant trop élevé reste visible sur sa remorque, dans la colonne [[pv_client_back]]. Si vous acceptez une petite différence, cochez [[pv_settle]].

= Reste d’un client = ventes + montants rendus − montants reçus − douane payée par le client

> note: [[pv_kind_company]] crée un paiement dans la page [[nav_payments]]. Ne le saisissez pas une deuxième fois.

## Dettes transporteurs

Chaque expédition a une ligne pour le coût de son transport.

![carrier_debts] Dettes transporteurs
(1) Ouvrir le compte de transport de l’expédition sélectionnée.
(2) Coût du transport, avances et reste à payer.

### Enregistrer le coût et les avances

1. Sélectionnez l’expédition et cliquez sur [[btn_edit]].
2. Saisissez le coût du transport et la devise.
3. Saisissez les deux premières avances, avec leurs frais et leurs dates.
4. Cliquez sur [[btn_add_line]] pour chaque paiement suivant.
5. Enregistrez.

![carrier_debt_form] Compte de transport
(1) Coût convenu du transport.
(2) Avance versée au transporteur. Les frais se saisissent à part.
(3) Clôture la dette à la main.
(4) Paiements après la deuxième avance.

= Reste = coût du transport − avances − paiements supplémentaires

> note: Les frais de virement ne réduisent pas la dette envers le transporteur. La dette se clôture d’elle-même quand le coût du transport est entièrement payé.

# {#attachments} Pièces jointes

Les expéditions, dédouanements, liquidations, factures et paiements peuvent contenir des fichiers. Oudex copie chaque fichier dans ses archives : l’original peut être déplacé ou supprimé.

![attachments] Pièces jointes d’une expédition
(1) Filtrer par nom de fichier.
(2) Type du document à ajouter.
(3) Ajouter un ou plusieurs fichiers de ce type.
(4) Copier des fichiers vers un dossier.
(5) Fichiers de l’enregistrement, avec leur type et leur date.

## Types de documents

| Enregistrement | Types |
| Expédition | CMR, liste de colisage, certificat phytosanitaire, CMR France, facture, fiche chauffeur, fiche de poids, CMR de déchargement |
| Dédouanement | Facture de douane, autre |
| Liquidation | Liquidation, autre |
| Facture | Facture PDF, autre |
| Paiement | Reçu de virement, autre |

## Ajouter un document

1. Sélectionnez la ligne et cliquez sur [[btn_pieces]].
2. Choisissez le type de document.
3. Cliquez sur [[btn_add]] et choisissez le fichier.

**Résultat :** le fichier est dans la liste, et son type apparaît au-dessus du tableau quand la ligne est sélectionnée.

> tip: Choisissez le type exact. Le filtre des documents et l’export fusionné en dépendent.

## Exporter des documents

1. Sélectionnez les lignes, si vous ne les voulez pas toutes.
2. Cliquez sur [[btn_export_pj]].
3. Choisissez la source, le type, la société, le client et les dates.
4. Cliquez sur [[btn_export]] et choisissez un dossier.

![attachment_export] Export des pièces jointes

Les copies portent le nom du type et de la remorque. Un fichier existant n’est jamais remplacé.

> note: Pour votre sécurité, Oudex ne lance pas un programme reçu en pièce jointe.

# {#merge} Export de dossier fusionné

Cette page réunit les documents d’une ou de plusieurs remorques dans un seul PDF, dans l’ordre de votre choix.

![merged_export] Export de dossier fusionné
(1) Recherche, société et client.
(2) Groupes de documents à inclure, avec leur ordre.
(3) Documents d’expédition à inclure.
(4) Cocher ou décocher toutes les lignes visibles.
(5) Lancer l’export.
(6) Remorques, avec les documents disponibles pour chacune.

## Constituer un dossier

1. Cochez les remorques.
2. Cochez les groupes de documents et réglez leur ordre : 1 vient en premier.
3. Cliquez sur [[att_merge_export_single]] pour un seul PDF, ou sur [[att_merge_export_folder_line]] pour un PDF par ligne.
4. Choisissez où enregistrer.

**Résultat :** un message donne le nombre de documents fusionnés et la liste de ceux qui n’ont pas pu l’être.

| Situation | Ce que fait le programme |
| La facture ou la liquidation a un PDF archivé | Il l’utilise |
| Elle n’en a pas | Il le crée |
| PDF ou image | Il l’ajoute |
| Word, Excel ou autre format | Il l’écarte et le signale |
| PDF protégé par un mot de passe | Il l’écarte et le signale |

# {#reports} Rapports

Tous les rapports s’ouvrent dans Excel, sauf la liquidation et le relevé client, en PDF. Ils reprennent les lignes visibles et sont en français ; les listes suivent la langue de l’interface. En haut de chaque feuille se trouvent les filtres utilisés et les montants clés. Filtrez le tableau dans Excel : les totaux suivent. Chaque feuille s’imprime en format A4.

| Rapport | Où | Contenu |
| [[btn_excel]] | Toutes les listes | Les lignes et colonnes à l’écran |
| [[btn_shipments_situation_export]] | [[nav_shipments]] | Montants, paiements et étape suivante de chaque expédition |
| [[btn_shipments_status_export]] | [[nav_shipments]] | Documents présents et manquants |
| [[btn_liquidations_situation_export]] | [[nav_liquidations]] | Synthèse des liquidations et de leur paiement |
| [[btn_liquidation_detail_excel]] | [[nav_liquidations]] | Détail du calcul, prix moyens et analyse |
| [[btn_pdf]] | [[nav_liquidations]] | Liquidation imprimable |
| [[btn_accounting_report]] | [[nav_payments]] | Virements, frais et comptes |
| [[btn_client_balances]] | [[nav_client_debts]] | Solde réel et ancienneté des dettes |
| [[btn_client_statement]] | [[nav_client_debts]] | Relevé de compte en PDF |
| [[btn_partner_report]] | [[nav_partner_view]] | Ventes, commission et solde du partenaire |

# {#data} Données et sauvegardes

Les données vous appartiennent et restent sur cet ordinateur. Personne d’autre n’en fait de copie : les sauvegardes sont sous votre responsabilité.

![settings] Page des paramètres
(1) Sauvegardes, transferts, réinitialisation et mises à jour.
(2) Ouvrir les dossiers du programme.
(3) Couleurs de l’interface.
(4) Emplacement des documents, des exports et des sauvegardes.
(5) Version du programme et des données.

## Sauvegarder

1. Ouvrez [[nav_admin]] et cliquez sur [[btn_create_backup_zip]].
2. Choisissez un dossier.
3. Copiez le fichier sur un disque externe ou dans un stockage en ligne protégé.

**Résultat :** un seul fichier ZIP contient la base et toutes les pièces jointes.

> important: Sauvegardez au moins une fois par semaine, et avant chaque mise à jour, import ou réparation. Une sauvegarde gardée seulement sur le même ordinateur est perdue avec lui.

## Restaurer

1. Cliquez sur [[btn_restore_backup]] et choisissez le fichier.
2. Lisez la confirmation et acceptez.

**Résultat :** les données de la sauvegarde remplacent les données actuelles. Le programme garde d’abord une copie de la base actuelle et indique où elle se trouve.

> caution: Tout ce qui a été saisi depuis la sauvegarde disparaît du programme.

## Transférer les données vers un autre ordinateur

Installez la même version d’Oudex sur les deux ordinateurs.

| Besoin | Sur le premier ordinateur | Sur le second ordinateur |
| Tout | [[btn_export_data]] | [[btn_import_data]] |
| La base, sans les fichiers | [[btn_export_data_db_only]] | [[btn_import_data_db_only]] |
| La base et les fichiers récents | [[btn_export_data_recent]] | [[btn_import_data_recent]] |

> caution: Un import remplace la base du second ordinateur. Il ne réunit pas les deux. Une seule personne à la fois doit saisir, puis transmettre le fichier.

## Réinitialisation complète

[[btn_factory_reset]] supprime la base et les pièces jointes archivées, puis repart d’une base vide. Les sauvegardes et les exports sont gardés. La réponse proposée est Non.

## Dossiers

| Contenu | Emplacement |
| Base de données et réglages | `%APPDATA%\Oudex` |
| Pièces jointes | `%APPDATA%\Oudex\storage\Archives` |
| Exports | `%APPDATA%\Oudex\storage\Exports` |
| Sauvegardes | `%APPDATA%\Oudex\storage\Backups` |
| Vos modèles de facture | `%APPDATA%\Oudex\templates` |
| Journal des erreurs | `errors.log`, dans le dossier de la base |

Les ordinateurs qui utilisaient le programme sous son ancien nom gardent le dossier `%APPDATA%\TradeManagerPro`.

# {#updates} Mises à jour et sécurité

## Mettre à jour le programme

Oudex cherche une nouvelle version à son démarrage, s’il y a une connexion. Vous pouvez aussi la chercher à tout moment.

1. Créez une sauvegarde.
2. Dans [[nav_admin]], cliquez sur [[btn_verify_updates]].
3. Si une nouvelle version est disponible, cliquez sur [[btn_update_prog]].
4. Acceptez. Le programme télécharge l’installateur, le contrôle, se ferme et lance l’installation.

![updates] Centre de mise à jour
(1) Chercher les mises à jour.
(2) Version de cet ordinateur.
(3) Version disponible. Elle est mise en évidence si elle est plus récente.
(4) Installer cet élément.
(5) Avancement et résultat.

**Résultat :** la nouvelle version s’ouvre avec les mêmes données.

Les trois autres lignes servent aux sociétés qui distribuent leurs données depuis un serveur privé. Sans ce serveur, elles restent inactives.

> caution: [[btn_update_data]] et les deux lignes suivantes remplacent les données de cet ordinateur par celles du serveur. Une sauvegarde est faite avant.

## Ce qui protège vos données

- Un installateur n’est accepté que si son empreinte SHA-256 est celle qui a été publiée.
- Les mises à jour ne sont lues que depuis des adresses sécurisées `https`.
- Aucune donnée sur votre activité n’est envoyée lors de la recherche d’une mise à jour. Le site qui l’héberge voit l’adresse de votre connexion, comme pour toute page.
- Vos modèles et vos réglages sont conservés par les mises à jour.

## Ce que vous devez protéger

- Verrouillez la session Windows quand vous quittez l’ordinateur.
- N’envoyez pas une sauvegarde par courriel ordinaire : elle contient des coordonnées bancaires et tous vos clients.
- Téléchargez Oudex uniquement depuis sa page officielle : `github.com/OudexSA/Oudex`.

# {#trouble} Dépannage

Lisez le message en entier, puis cherchez la situation ci-dessous. Une opération refusée ne change rien dans les données.

## Saisie

| Situation | Cause | Que faire |
| Un nom manque dans une liste | La référence n’existe pas ou a été supprimée | Créez-la dans les référentiels |
| Un partenaire n’est pas proposé | Il n’est pas marqué comme partenaire | Cochez [[lbl_is_partner]] dans sa fiche |
| Le numéro d’expédition est refusé | Une expédition active le porte déjà | Recherchez-la, puis utilisez le numéro suivant |
| Les frais de douane sont à zéro dans la liquidation | Aucun dédouanement n’est lié à cette expédition | Vérifiez la société, la remorque et la date du dédouanement |
| Une liquidation ne peut pas être supprimée | Elle est facturée ou payée | Supprimez le paiement, puis la facture |
| La devise d’une facture ne peut pas changer | Elle a un paiement | Corrigez d’abord le paiement |
| Une affectation est refusée | Elle dépasse le reste dû, ou la devise est différente | Corrigez la part ou le paiement |
| Un client doit encore après un virement | Le virement n’est pas affecté | Modifiez-le et choisissez la facture |

## Documents

| Situation | Cause | Que faire |
| La facture PDF a une mise en page simple | Microsoft Excel n’est pas disponible | Installez Excel, ou envoyez le PDF tel quel |
| Le mauvais modèle est utilisé | Le modèle appartient à une autre société ou manque | Lisez la ligne sous [[lbl_invoice_template]] dans la fiche de la société |
| Un fichier ne peut pas être enregistré | Il est ouvert dans un autre programme | Fermez-le et exportez de nouveau |
| Un document manque dans le PDF fusionné | Son format n’est pas pris en charge, ou il a un mot de passe | Convertissez-le en PDF sans mot de passe et joignez-le de nouveau |

## Programme

| Situation | Cause | Que faire |
| L’installateur dit qu’Oudex est ouvert | Le programme fonctionne encore | Fermez-le, puis cliquez sur Réessayer |
| La recherche de mises à jour échoue | Pas de connexion, ou elle est bloquée | Vérifiez la connexion et recommencez |
| Des données semblent manquer | Un filtre ou une recherche est actif | Videz la recherche et remettez les filtres sur Tous |
| Une erreur inattendue apparaît | Voir `errors.log` | Notez ce que vous faisiez et envoyez ce fichier à votre support |

> important: Avant d’envoyer `errors.log`, ouvrez-le et vérifiez qu’il ne contient rien de confidentiel.

# {#appendix} Annexes

## Raccourcis clavier

| Touches | Action |
| `F5` | Recharger la page |
| `Ctrl+Q` | Fermer le programme |
| `↑` `↓` puis `Entrée` | Se déplacer dans le menu latéral et ouvrir une page |
| `Tab` | Champ suivant |
| `Échap` | Fermer un formulaire sans enregistrer |

## Glossaire

| Terme | Signification |
| Affectation | Part d’un paiement attribuée à une facture ou à une remorque |
| Avance, acompte | Montant reçu avant la facture définitive |
| Certificat phytosanitaire | Document officiel sur l’état sanitaire des végétaux |
| Client final | Acheteur de la marchandise vendue par un partenaire |
| CMR | Lettre de voiture internationale du transport routier |
| Consignation | Vente par un partenaire pour le compte de l’exportateur, contre une commission |
| Liquidation | Compte des ventes d’une remorque, jusqu’au net à facturer |
| NIF, NIS, RC | Numéros fiscal, statistique et de registre du commerce |
| Rapprochement | Montant qui explique un écart avec le document du partenaire |
| Reste dû | Partie d’une facture qui n’est pas encore payée |
| RIB, SWIFT | Relevé d’identité bancaire et code bancaire international |

## Contrôles quotidiens et mensuels

| Quand | Contrôle |
| Chaque jour | Expéditions en route ; réceptions à enregistrer ; virements à affecter |
| Chaque semaine | Dossiers sans documents ; liquidations non facturées ; sauvegarde copiée ailleurs |
| Chaque mois | Dettes clients et transporteurs ; rapport comptable ; restauration d’une sauvegarde sur un autre ordinateur |
