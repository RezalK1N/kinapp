# Onglet Kfet

Lecture seule de la BDD de GestionKIN (le site kfet.rezal.fr ne change pas). Pas de
débucquage dans Kinapp pour l'instant : ce sera réservé plus tard à un groupe LDAP.

## Ce que voit un PG

- **Mon compte** : solde (`users.credit`), stats des 12 derniers mois, classiques,
  historique (consos + rechargements Lydia), par pages de 46.
- **Stats** : stats générales des `KFET_STATS_DAYS` derniers jours (CA par jour, par
  lieu, top produits, heures de pointe).
- **Chercher** : recherche de PG par bucque, nom, prénom, fam's ou prom's, avec le
  solde (`KFET_SEARCH_SHOW_BALANCE=false` pour le masquer).

## Branchement

```
KFET_DATABASE_URL=mysql://kinapp_ro:…@10.77.46.14:3306/GestionKIN
```

MySQL 5.5 en latin1, dates en timestamps Unix. Kinapp s'y connecte en PyMySQL (Django
5.2 refuse MySQL < 8) et ne fait que des `SELECT`. Les droits nécessaires, colonne par
colonne :

```sql
GRANT SELECT (id, bucque, fams, proms, credit, nom, prenom, email, deleted, blairal) ON GestionKIN.users TO 'kinapp_ro'@'%';
GRANT SELECT (id, users_id, consomateur_id, produits_id, date, montant, quantite) ON GestionKIN.consos TO 'kinapp_ro'@'%';
-- consos_lydia : plus lue depuis le 2026-12-10 (demandes « en attente », voir recharge.md)
GRANT SELECT (id, name, categorie_id) ON GestionKIN.produits TO 'kinapp_ro'@'%';
GRANT SELECT (id, name, entity_id) ON GestionKIN.categories TO 'kinapp_ro'@'%';
GRANT SELECT ON GestionKIN.entities TO 'kinapp_ro'@'%';
```

Onglet C'vis (optionnel, lu dès que le droit existe, sinon l'onglet s'en passe) :

```sql
-- dispos = stock disponible (-1 = non suivi)
GRANT SELECT (prix, deleted, dispos) ON GestionKIN.produits TO 'kinapp_ro'@'%';
```

Les textes en UTF-8 rangés dans des colonnes latin1 (« JÃ©rÃ´me ») sont réparés à la
lecture.

## Notification « solde bas »

`kfet/solde.py`, lancé toutes les 2 minutes par `jobs` (`manage.py kfet_solde`) : un PG relié à sa
fiche reçoit une notification quand son solde passe sous `KFET_LOW_BALANCE` (1 € par défaut). Une
seule par passage sous le seuil, réarmée quand le solde y remonte. Au premier relevé, rien n'est
envoyé. Réglage dans le Profil (activé par défaut) ; « Aucune » coupe aussi celle-ci. Lecture de
`users(id, credit, deleted)` seulement : aucun droit de plus à donner.

## Performance (1,8 M de consos)

- Tout ce qui concerne un PG passe par l'index `(users_id, date)`.
- Les stats générales ne sont **jamais** calculées à la volée : elles sont stockées
  dans Kinapp (`StatsSnapshot`) et recalculées au plus une fois toutes les
  `KFET_STATS_TTL` secondes (4677 par défaut), sur l'index `(date)`. On peut aussi les
  recalculer en cron : `docker compose exec api python manage.py kfet_stats`.

## Conventions de GestionKIN

- `consos.montant` > 0 : conso (débit) ; < 0 : rechargement (ex. produit HelloAsso).
- `consos_lydia` : demandes de recharge créées **avant** paiement (montant négatif),
  payées ou non. Kinapp ne la lit pas : le crédit réel est la conso de montant < 0.
- Solde = `users.credit`.
- Quelques lignes sont datées dans le futur (2033) : Kinapp ne lit que `date <= maintenant`.
- `consomateur_id` peut différer de `users_id` (le payeur) : l'historique l'indique
  (« pour Untel »). L'historique part de `users_id`, qui est indexé.

Dans l'appli, les montants sont affichés du point de vue du PG : conso en négatif,
rechargement en positif.

## Lien compte niki ↔ fiche Kfet

Il n'y a pas d'identifiant commun. Kinapp essaie, dans l'ordre (`KFET_MATCH`) :

1. `phone` : téléphone de niki (`appuser_utilisateur.phone`) = `users.blairal`, après
   normalisation (chiffres seuls, `+33`/`0033` → `0`, 10 chiffres). Seulement si le
   numéro est unique côté Kfet. ~589 PGs, 0 désaccord avec le nom. Le blairal n'est
   jamais affiché.
2. `name` : prénom + nom sans accents ni majuscules, une seule fiche. ~549 PGs.
3. `email` : même email, une seule fiche. ~106 PGs.

Une fiche Kfet peut être reliée à plusieurs comptes niki (cas réels). Sans
correspondance, le PG cherche sa fiche dans l'onglet Kfet et appuie sur « C'est moi » ;
un admin ou un ZiKfet valide la demande (onglet Demandes). Les liens sont visibles et
corrigeables dans `/admin` > Liens Kfet.

La fiche Kfet sert aussi à remplir bucque, fam's et prom's (plus fiables que niki) dans
le profil et l'annuaire. Priorité : saisie du PG > fiche Kfet > niki.

## Questions ouvertes

- Les lignes `consos` sans produit sont affichées comme « Opération ».
