# Recette V24 — Examens blancs CDPO, 80 questions

Branche de recette uniquement. Le lecteur est désactivé par défaut. Aucun sujet,
corrigé, dossier candidat, code d’accès ou export de base n’est livré ici.

## Activation dans un environnement isolé

1. Utiliser une base de recette distincte, des invitations temporaires et des
   quiz fictifs. Vérifier la disponibilité de la reprise v23 et, en PostgreSQL,
   de la table privée de progression existante. Aucune migration supplémentaire.
2. Régler les trois variables ci-dessous dans l’environnement de cette instance.
   Ne recopier ni secrets ni connexions de la plateforme publique.
3. Démarrer l’application habituelle. Les tests navigateur décrits plus bas
   configurent eux-mêmes leur instance locale et les invitations, sans import.
4. Dans l’espace formateur : **Formation → Historique quiz → Tester les
   80 questions**. L’aperçu n’écrit ni copie ni note. Le bouton de retour rejoint
   l’éditeur. Pour un aperçu sur une seule question modifiée, utiliser **Modifier
   une question → Aperçu stagiaire** : le même lecteur s’ouvre sur le bon numéro.
5. Pour la passation : affecter le quiz préparé à la promotion d’essai, utiliser
   son invitation apprenant, choisir la série et démarrer. Les fenêtres d’accès
   de la promotion restent applicables : prévoir assez de temps pour la passation.

| Variable | Valeur de recette | Fonction |
| --- | --- | --- |
| QUIZ_RESUME_ENABLED | 1 | Reprise v23 obligatoire, notamment pour le QCM chronométré |
| QCM80_ENABLED | 1 | Active les nouveaux départs chronométrés et le traitement des échéances |
| QCM80_MINUTES | 180 | Durée entière de 1 à 480 minutes, figée au départ de la tentative ; utiliser 1 ou 2 pour les essais courts |

Le choix est fait par structure et nature du quiz CDPO enregistré, jamais par
numéro. Un examen de 80 choix uniques sans mode d’atelier, avec 3 propositions
visibles et une clé de correction valide par question est éligible. Une réponse
d’abstention historique est masquée sans décaler la correction. Les images et
l’ajout d’un quatrième choix visible ne sont pas pris en charge dans ce format.
Aucun chronomètre n’est ajouté aux anciennes tentatives, aux ateliers, au
pré-assessment ni aux écrits. Les anciennes règles d’affectation sont conservées.

## Points de contrôle

- À 180 minutes, vérifier que le compte à rebours commence au démarrage, non à
  l’ouverture du menu. Vérifier les alertes à 15, 5 et 1 minute.
- Dans les deux séries, contrôler les trois choix et les 80 numéros. Naviguer à
  la souris et au clavier, sauter une question, revenir à la première. Sur petit
  écran, ouvrir « Mon parcours ». Le vert veut dire « répondu », pas « juste ».
- Marquer et démarquer une réponse. Filtrer les repères et les questions à
  faire. Un drapeau n’efface jamais le choix et ne bloque pas la remise.
- Attendre la confirmation automatique. Créer quatre sauvegardes manuelles :
  seules les trois dernières figurent dans « Mes sauvegardes ». Modifier une
  réponse, quitter et se reconnecter sous la même identité dans un autre
  navigateur. Restaurer un point après confirmation : numéro, choix et repères
  reviennent, jamais le temps. La restauration remplace les changements plus
  récents, y compris ceux enregistrés automatiquement.
- Ne pas quitter en cas d’erreur de sauvegarde : réessayer et attendre le reçu.
  Un deuxième onglet ne peut pas écraser une révision déjà avancée.
- Relire, annuler puis confirmer. Attendre une seule remise, 80 lignes de
  correction, un point par bonne réponse, zéro par réponse incorrecte ou absente.
  Vérifier la correction dans les résultats. Les points de reprise du brouillon
  ne sont plus restaurables après remise.
- À durée réduite, attendre une échéance onglet ouvert puis une autre navigateur
  fermé. La dernière version acceptée avant l’échéance fait foi. Les réponses
  encore en transit ou hors connexion ne sont pas prises en compte.

## Traitement des échéances et retour arrière

L’échéance est conservée dans le brouillon privé, sans horloge pilotée par le
navigateur. La base refuse les réponses tardives. Un processus actif balaie les
échéances au démarrage puis toutes les 30 secondes ; la reprise du menu vérifie
également les brouillons échus de l’utilisateur. La correction est transactionnelle
et peut être rejouée après une panne sans doubler une note.

Si l’hébergement se met en veille, le résultat peut être matérialisé seulement
au réveil. Pour une clôture indépendante de cet hébergement, prévoir un lanceur
protégé qui exécute régulièrement `python -m utils.qcm80_expiry` avec le même
environnement privé. Aucun planificateur externe n’est installé par ce dépôt.

Pour revenir en arrière : suspendre les nouveaux départs, garder les deux
variables d’activation à 1 et le service actif le temps de finir les copies déjà
commencées. Vérifier qu’il ne reste plus de brouillon chronométré. Ensuite passer
QCM80_ENABLED à 0, ou rétablir la version précédente. Ne pas supprimer de ligne,
restaurer une ancienne base ni faire reprendre un brouillon V24 par le code v23.
Ne publier ni basculer une promotion réelle sans validation distincte.

## Contrôles automatisés

Depuis la racine, avec les dépendances du projet, pytest et Playwright/Chromium :

```sh
python -m pytest -q -rs tests
python tests/browser_qcm80.py
python tests/browser_qcm80_streamlit.py
QCM80_TEST_EXPIRY=1 python tests/browser_qcm80_streamlit.py
```

CHROMIUM_PATH peut indiquer un exécutable local. Pour inclure les contrôles
PostgreSQL, définir QUIZ_ACCESS_TEST_DSN **uniquement** pour une instance 16
locale, vierge et jetable, base quiz_access_ci. Les tests créent des schémas et
des rôles. Ne jamais utiliser un serveur ou compte de production. Les contrôles
des écrits nécessitant les sujets privés sont ignorés sans CDPO_DOSSIER.
