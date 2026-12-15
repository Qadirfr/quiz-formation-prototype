# Reprendre un entraînement individuel

La sauvegarde est **désactivée par défaut**. Elle n’exige ni réimport ni changement des quiz. L’initialisation PostgreSQL est une opération d’administration séparée, jamais exécutée depuis une connexion stagiaire. Ne pas activer sur une promotion qui compose.

## Côté stagiaire

Dans « Quiz préparé » ou « Banque de questions », le compte individuel retrouve ses entraînements ouverts. « Reprendre » conserve la même tentative, le questionnaire tel qu’il était au démarrage et les réponses enregistrées, même après un changement de poste. La date de dernière sauvegarde est affichée en heure de Paris. « Recommencer » demande une confirmation avant d’effacer le brouillon de cet essai seulement.

| Activité | Moment de la sauvegarde |
| --- | --- |
| Pré-assessment, lecteur classique et QCM (y compris 80 questions) | Les modifications proches sont regroupées. Le stagiaire peut avancer sans attendre chaque écriture. La remise attend la sauvegarde. |
| Ateliers avec corrigé par cas | Chaque réponse validée est enregistrée avant d’afficher le corrigé et reste verrouillée. Reprise au premier cas non validé, ou accès au bilan si tous les cas sont validés. |
| Banque et autres quiz mixtes | Une question à la fois, avec sauvegarde des changements reçus par Streamlit. Pour les champs texte, sortir du champ avant de quitter. Une seule série libre en cours par stagiaire. |

Utiliser **Quitter et reprendre plus tard** et attendre le retour au menu. Une fermeture brutale peut perdre les dernières modifications non confirmées. En cas d’erreur, garder l’onglet ouvert et réessayer. Les choix non validés d’un atelier ne sont pas conservés. Une tentative commencée avant activation ne possède pas de sauvegarde récupérable.

Les mêmes droits et dates s’appliquent à l’ouverture et à la reprise. La fermeture d’une activité bloque la reprise sans supprimer le brouillon. Une réouverture donne à nouveau accès à la même tentative. Deux onglets ne peuvent pas écraser la même version. Ne pas réattribuer le même compte à une autre personne. Les séances pilotées, le compte pilote partagé et les examens écrits conservent leurs mécanismes actuels. Aucune transmission à un service d’IA.

## Côté formateur

Dans « Résultats », activer « Voir les entraînements en cours » pour consulter le nom, la promotion, le quiz, le nombre de questions renseignées et l’heure de dernière sauvegarde. Ce compteur peut inclure une réponse partielle. Il ne prouve pas qu’un stagiaire est actuellement connecté. Seuls les bilans remis apparaissent dans la liste des résultats même lorsque la fonction est désactivée.

## Mise en service et retour arrière

1. Vérifier la sauvegarde du code et de la base, la version de départ et les droits du propriétaire de l’application. Prévoir un créneau hors épreuve : une mise à jour ou une modification des paramètres Streamlit peut redémarrer l’application et interrompre les connexions. Vérifier les tentatives en cours avec le formateur.
2. Sur une base de recette puis sur la cible autorisée, vérifier que les schémas de `deployment/learner_access.sql` existent déjà. Exécuter uniquement `deployment/quiz_progress.sql` avec le propriétaire de l’application. Cette migration ajoute la table privée `formation_stagiaires.quiz_progress`, sans vue publique. Vérifier propriétaire, clés étrangères, unicité, RLS et absence de droits pour les rôles publics. Ne pas publier ce schéma dans l’API.
3. Déployer le code option désactivée. Dans l’environnement de validation, mettre `QUIZ_RESUME_ENABLED = "1"` dans les paramètres Streamlit ou la variable d’environnement. Cette option est globale : elle s’applique aux nouvelles tentatives des comptes nominatifs, quiz déjà programmés compris. Ne pas la confondre avec l’ouverture d’un quiz à une promotion.
4. Avec deux comptes de test, vérifier : abandon explicite, reprise sur un autre navigateur sans perte ni doublon, fermeture/réouverture par le formateur, conflit de deux onglets, échec réseau, remise unique et bilan détaillé. Contrôler une tentative de 20, 40 et 80 questions, la banque, l’aperçu formateur et le parcours écrit inchangé. Comparer les temps d’affichage et de validation avec/sans sauvegarde dans l’environnement cible, pour la taille réelle de la promotion. N’activer en production qu’après confirmation.
## Retour arrière sans restauration de base

1. Suspendre les nouveaux départs et prévenir les stagiaires. Attendre la confirmation des sauvegardes et la sortie des personnes en ligne avant tout redémarrage. Noter les activités et dates à rétablir. Un changement de configuration peut interrompre les connexions.
2. En priorité, remettre `QUIZ_RESUME_ENABLED = "0"`. Contrôler avec un compte test que les boutons de reprise disparaissent et qu’une copie non remise n’apparaît pas comme une note à zéro. Les résultats déjà remis doivent rester consultables. Aucune suppression de donnée ni restauration d’une ancienne base.
3. En cas de problème avec le code lui-même, préparer le rétablissement de la **révision de secours identifiée dans la demande de fusion**. C’est la v23 précédente avec deux protections : ignorer les essais non remis dans les bilans et ne pas réutiliser un brouillon comme tentative classique du pré-assessment. Ne pas redéployer la v23 brute tant qu’il existe des brouillons. Ne pas forcer une réécriture de l’historique Git ; en cas de travaux concurrents, vérifier les différences avant de valider le retour.
4. Laisser la table privée en place. Tant que la reprise est désactivée, les anciennes copies sauvegardées ne sont pas proposées. Ne pas faire recommencer ces épreuves à leurs auteurs : cela créerait une tentative distincte. Un essai démarré sans sauvegarde ne deviendra pas récupérable rétroactivement.
5. Pour réactiver, vérifier le code, la table et les accès, remettre l’option à 1 hors passation et vérifier que le même brouillon est proposé au compte de test, avec la bonne position et le bon nombre de réponses. Vérifier la remise et la restitution unique avant de rouvrir les épreuves.

Les questions et le barème du brouillon restent sur le serveur. Seuls les choix modifiés et la position sont mis à jour. La remise écrit les réponses, calcule le bilan et retire le brouillon en une transaction. En cas d’échec, la sauvegarde antérieure reste disponible. L’abandon explicite conserve la trace du démarrage mais ne crée ni note ni réponse finale. Les brouillons non remis ne sont pas purgés automatiquement à la fermeture de la formation. Définir leur durée de conservation et prévoir leur revue avant généralisation.

## Vérification reproductible

Utiliser des bases jetables uniquement. Le test PostgreSQL requiert un service local isolé dont la base s’appelle `quiz_access_ci`, indiqué par `QUIZ_ACCESS_TEST_DSN`. Il teste la migration, les restrictions de lecture, les écritures concurrentes, la remise et son annulation transactionnelle.

```sh
python -m compileall -q app.py utils
python -m pytest -q tests/test_quiz_progress.py tests/test_resume_*.py
python -m pytest -q tests/test_enrolment_postgres.py tests/test_quiz_progress_postgres.py
```

Ne pas assimiler les mesures SQLite ou PostgreSQL local aux délais du réseau vers Supabase.
