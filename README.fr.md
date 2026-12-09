<p align="center"><img src="docs/banner.svg" alt="Shopify Offline" width="100%"></p>

<p align="center"><a href="README.md">English</a> · <b>Français</b></p>

**Shopify Offline** garde une copie de vos commandes Shopify sur votre ordinateur, pour pouvoir les chercher et les
lire là où le réseau est mauvais ou absent : un atelier, un garage, un entrepôt, un stand de marché, une réserve en
sous-sol.

Elle se synchronise toute seule dès que le réseau revient, et d'un clic quand vous voulez.
Elle ne fait que **lire** votre boutique : elle ne modifie jamais une commande.

<p align="center"><img src="docs/screenshot.png" alt="Recherche d'une commande" width="100%"></p>

## Ce que ça fait

- **Des filtres, comme dans l'admin Shopify.** La variante (taille, couleur…) et les propriétés des articles
  deviennent d'elles-mêmes des menus de filtre, avec le nombre de commandes derrière chaque valeur. Deux valeurs d'un
  même filtre s'additionnent (30x40 ou 40x50), deux filtres se cumulent (30x40 et noir), et tout marche avec la barre
  de recherche. **Uniquement ça** ne garde que les commandes sans rien d'autre : que du 30x40 noir, sans
  40x50 ni blanc à côté. Des clients qui écrivent les propriétés dans leur langue ? Regroupez « Black », « Schwarz » et
  « Noir » sous un seul libellé dans les réglages.
- **Tout se cherche.** Numéro de commande, client, e-mail, téléphone, adresse, ville, produit, variante, SKU,
  propriétés d'article, metafields, numéro de suivi, tags, notes. Tapez quelques mots dans n'importe quel ordre :
  chaque mot doit apparaître quelque part dans la commande. Accents et majuscules ne comptent pas. Un `-` devant un
  mot l'exclut.
- **Toute la commande sur un écran.** Articles avec variante, SKU, propriétés (gravure, couleur, taille, message
  cadeau…) et vignette. Les lots et options s'affichent sur la carte de l'article auquel ils appartiennent. Les liens
  sont cliquables.
- **Vous choisissez ce qu'on garde.** Le panneau de réglages (la roue dentée) liste ce qui peut être téléchargé :
  client, adresse, montants, transport et suivi, notes et tags, metafields, propriétés, vignettes. Ce qui est décoché
  n'est jamais téléchargé.
- **Français ou anglais**, d'après votre navigateur, modifiable dans les réglages.
- **Hors ligne.** La copie tient dans un seul fichier SQLite. Pastille verte : à jour. Pastille rouge : hors ligne,
  avec l'âge de la copie.
- **Synchro automatique**, toutes les 5 minutes par défaut, en ne téléchargeant que ce qui a changé. Sans réseau,
  elle réessaie chaque minute. Le bouton **Synchroniser** la lance tout de suite.

## Démarrage

### Avec Docker (recommandé)

Il faut **Docker** ([Docker Desktop](https://www.docker.com/products/docker-desktop/) sur Mac et Windows).

```bash
git clone https://github.com/ynzue-es/shopify-offline.git
cd shopify-offline
cp .env.example .env         # puis mettez votre boutique et votre clé dans .env
docker compose up -d         # ou : make up
```

Ouvrez `http://127.0.0.1:8777`. L'application redémarre avec l'ordinateur, et la copie des commandes vit dans un
volume Docker qui survit aux mises à jour (`git pull && docker compose up -d --build`). `docker compose logs -f`
montre ce qu'elle fait, `docker compose down` l'arrête.

Le conteneur tourne sous un utilisateur sans privilèges, sur un système de fichiers en lecture seule, sans capacités
Linux, et n'est publié que sur `127.0.0.1`. La clé est lue dans `.env` au lancement, jamais copiée dans l'image.

### Sans Docker

Il faut **Python 3.11 ou plus récent** ([python.org](https://www.python.org/downloads/)).

```bash
make install                 # ou : python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
make run                     # ou : .venv/bin/python app.py
```

## Obtenir la clé API

1. Dans l'admin Shopify : **Paramètres › Applications et canaux de vente › Développer des applications › Créer une
   application**.
2. **Configurer les niveaux d'accès de l'API Admin** : `read_orders`, `read_all_orders` (commandes de plus de
   60 jours), `read_customers` (noms et adresses).
3. **Installer l'application**, puis afficher le **jeton d'accès de l'API Admin** (`shpat_…`, montré une seule fois).
4. Dans `.env` :

   ```ini
   SHOPIFY_STORE=votre-boutique.myshopify.com
   SHOPIFY_ACCESS_TOKEN=shpat_...
   ```

Vous avez déjà une app du **Dev Dashboard** installée sur votre boutique ? Mettez son client ID et son secret
(`SHOPIFY_CLIENT_ID`, `SHOPIFY_CLIENT_SECRET`) à la place du jeton.

## Confidentialité

Les commandes restent sur votre ordinateur, dans `orders.db`. La page n'écoute que sur `127.0.0.1` et refuse les
requêtes venues d'autres sites. `.env` et `orders.db` sont exclus de git.

## Licence

[MIT](LICENSE). Projet indépendant, sans lien avec Shopify Inc. « Shopify » est une marque de Shopify Inc.
