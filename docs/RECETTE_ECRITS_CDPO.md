# Recette isolée · écrits CDPO 02 et 03

Base : `diagnostic-performance-v23` à `bf7d65a3958f4696f8ba9230e7b44c1b55866db8`.
Ne pas publier le dossier privé. Ni secrets, ni corrigés, ni copies ne font partie du code.
Le pilote écrit historique, la banque, les quiz et les promotions ne doivent pas être recopiés dans la recette.

## Mise en route réservée au développement

Utiliser Python 3.11+ dans un environnement isolé. Installer les dépendances de
`requirements.txt`, pytest, Playwright et Chromium pour les tests. Décompresser
l'archive approuvée hors du dépôt. Le validateur du dossier est autonome.
Les cinq fichiers chargés en base par l'importeur sont vérifiés par empreinte et structure.
Les deux insertions forment une seule transaction. Réimport identique = aucune écriture de contenu.
Divergence sur une identité déjà cataloguée = erreur explicite, aucun remplacement.

```bash
export CDPO_DOSSIER=/chemin/prive/Dossier_CDPO
export CDPO_RECETTE=1 APP_DATABASE_MODE=sqlite
export SQLITE_DB_PATH="$(mktemp -d)/essai.sqlite"
export CDPO_WRITTEN_ENABLED=02,03
python -m utils.written_catalog "$CDPO_DOSSIER"
# Fournir QUIZ_TRAINER_PASSWORD par un mécanisme privé dans la session de test.
python -m streamlit run app.py --server.address=127.0.0.1
```

Compte formateur → Mes stagiaires → créer une promotion et choisir les deux écrits
« Examen blanc rédactionnel ». Créer des invitations fictives. Candidat → Examen écrit.
Formateur → Copies à corriger → choisir l’écrit et saisir le code réservé de l’épreuve.
Les limites par question restent configurables avant le démarrage.
Le code d'invitation identifie un compte, pas une nouvelle tentative.

## Migrations et retour arrière

* SQLite : deux tables additives initialisées à côté de la base de test.
* PostgreSQL : sur une base locale jetable `quiz_access_ci`, installer le pilote écrit,
  les accès existants et la migration `deployment/cdpo_written_20261215.sql` avec
  psql, dans le rôle propriétaire de l'application. Les tables
  `formation_ecrite.written_timing` et `formation_ecrite.written_reviews` sont privées,
  sans privilèges publics ou API et avec RLS. Les sauvegardes restent liées à leur
  copie, les propositions et arbitrages successifs à leur révision.
* `CDPO_WRITTEN_ENABLED` : utiliser `off` pour suspendre les nouveaux départs, ou bien `02`, `03` ou `02,03`.
  Sans configuration non vide, en PostgreSQL le catalogue permet au formateur d’affecter uniquement les deux versions
  identifiées du pilote. En SQLite les nouveaux départs restent désactivés par défaut. Sans affectation explicite
  à une promotion, aucun nouveau sujet n’est ouvert à ses stagiaires.
  La désactivation ferme les départs. Ne pas supprimer l’activité de la promotion
  pendant une épreuve : cette action et la désactivation du compte suspendent l’accès.
  Les tentatives déjà parties vont à leur terme. Un contrôle serveur à la prochaine
  consultation, y compris formateur, clôture la copie à son échéance d’origine.
* Pour un repli, interdire les nouveaux départs, conserver le lecteur pour les
  tentatives en cours et les bilans. Ne pas revenir au lecteur historique sur les
  nouvelles lignes. Ne pas supprimer les tables et ne pas restaurer une sauvegarde
  sur des réponses plus récentes. Restaurer sur une base séparée et rapprocher.
* Aucun import de production intégré. L'importeur refuse les cibles PostgreSQL non
  locales. Après accord, prévoir un canal d’import privé distinct, limité aux deux
  versions, sauvegarde vérifiée, contrôle des comptages, contrôle des accès/rôles,
  essai pilote et activation graduelle. Aucun secret dans la ligne de commande.

## Contrôles

```bash
python "$CDPO_DOSSIER/04_Tests/verifier.py" --schemas
python -m pytest -q tests
python tests/browser_written_recette.py 02
python tests/browser_written_recette.py 03
```

Définir CHROMIUM_PATH si nécessaire. Pour la suite PostgreSQL fournir
QUIZ_ACCESS_TEST_DSN **uniquement** pour une instance locale vierge avec droits de
création des rôles de test, nommée quiz_access_ci. Sans dossier privé ni navigateur
les tests correspondants sont volontairement ignorés en CI publique. Rejouer la
recette privée avant toute bascule. Les tests de navigateur ne consultent aucun agent :
les propositions sont rejouées sur les mêmes textes avec une nouvelle référence
de test ; les tests serveur reprennent aussi les références originales inchangées.

## Frontières des fichiers

PRIVE est un fichier volontaire non chiffré contenant les brouillons, réservé à la
même tentative en cours ; COPIE est un reçu sans notes privées. DEMANDE est le seul
fichier destiné au Coach après contrôle des textes ; le retour est reconnu par son
contenu, pas par son nom. Les grilles manuelles et assistées sont des documents
internes, jamais des résultats étudiants. Une réimportation n’accorde aucun droit
de publication. Les exports historiques sont contrôlés par l’adaptateur ; une
ancienne copie dont le sujet diffère reste sur le lecteur historique. On ne crée
pas de copie officielle en téléversant une pièce de provenance inconnue.
