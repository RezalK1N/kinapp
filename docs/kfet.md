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
KFET_DATABASE_URL=mysql://kinapp_ro:…@172.20.0.7:3306/GestionKIN
```

MySQL 5.5 en latin1, dates en timestamps Unix. Kinapp s'y connecte en PyMySQL (Django
5.2 refuse MySQL < 8) et ne fait que des `SELECT`. Les droits nécessaires, colonne par
colonne :

```sql
GRANT SELECT (id, bucque, fams, proms, credit, nom, prenom, email, deleted) ON GestionKIN.users TO 'kinapp_ro'@'%';
GRANT SELECT (id, users_id, consomateur_id, produits_id, date, montant, quantite) ON GestionKIN.consos TO 'kinapp_ro'@'%';
GRANT SELECT (id, users_id, montant, date) ON GestionKIN.consos_lydia TO 'kinapp_ro'@'%';
GRANT SELECT (id, name, categorie_id) ON GestionKIN.produits TO 'kinapp_ro'@'%';
GRANT SELECT (id, name, entity_id) ON GestionKIN.categories TO 'kinapp_ro'@'%';
GRANT SELECT ON GestionKIN.entities TO 'kinapp_ro'@'%';
```

Les textes en UTF-8 rangés dans des colonnes latin1 (« JÃ©rÃ´me ») sont réparés à la
lecture.

## Performance (1,8 M de consos)

- Tout ce qui concerne un PG passe par l'index `(users_id, date)`.
- Les stats générales ne sont **jamais** calculées à la volée : elles sont stockées
  dans Kinapp (`StatsSnapshot`) et recalculées au plus une fois toutes les
  `KFET_STATS_TTL` secondes (4677 par défaut), sur l'index `(date)`. On peut aussi les
  recalculer en cron : `docker compose exec api python manage.py kfet_stats`.

## Lien compte niki ↔ fiche Kfet

Il n'y a pas d'identifiant commun. À la première visite, Kinapp cherche la fiche Kfet
(`KFET_MATCH`, dans l'ordre) :

1. `email` : même email, une seule fiche non supprimée ;
2. `name` : même nom, prénom et prom's, une seule fiche.

Le lien trouvé est retenu dans `/admin` > Liens Kfet, où un admin peut aussi le
corriger ou le saisir à la main (un lien manuel prime toujours). Sans lien, le PG voit
un message lui demandant de contacter le Rézal.

## Questions ouvertes

- Signe de `consos.montant` : les débits sont supposés négatifs, les lignes sans
  produit sont affichées comme « Opération ».
- Taux de rapprochement réel par email et par nom (en cours de mesure).
