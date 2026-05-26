# ecom-brand-watcher

Petit outil serverless qui surveille une page de marque sur un site e-commerce et
t'envoie un email à chaque fois que de nouveaux articles apparaissent.

## Architecture

![Screenshot](ecom-brand-watcher.svg)

Tout tourne dans la région `eu-west-3` (Paris). Coût estimé : **0 €/mois**
(Free Tier permanent AWS pour Lambda, SNS, DynamoDB et EventBridge).

## Obtenir les clés de l'API de recherche

Le site cible utilise une API de recherche. Les clés sont publiques (elles
transitent en clair dans ton navigateur) :

1. Ouvre la page à surveiller dans ton navigateur.
2. Ouvre les DevTools → onglet **Réseau**, filtre par `search`.
3. Clique sur une requête vers l'API de recherche → en-têtes de la requête :
   - Application ID → c'est ton `search_app_id`
   - API Key → c'est ton `search_api_key`

Renseigne ces deux valeurs dans `terraform.tfvars` (voir `terraform.tfvars.example`).

## Pré-requis

- Un compte AWS.
- [Terraform](https://developer.hashicorp.com/terraform/downloads) installé (`terraform --version` → ≥ 1.3).
- L'AWS CLI configurée avec un profil qui peut créer Lambda/IAM/SNS/DynamoDB
  (`aws configure` ou variables d'environnement
  `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`).

## Déploiement (premier coup)

```bash
cd terraform

# 1. Crée ton fichier de variables
cp terraform.tfvars.example terraform.tfvars
# Édite terraform.tfvars et renseigne ton email dans alert_email

# 2. Initialise Terraform
terraform init

# 3. Vérifie ce qui va être créé
terraform plan

# 4. Déploie
terraform apply
# Tape "yes" quand il demande confirmation
```

Après quelques minutes :

1. **Confirme l'abonnement SNS.** AWS t'enverra un email
   "AWS Notification - Subscription Confirmation" depuis
   `no-reply@sns.amazonaws.com`. Clique sur le lien
   "Confirm subscription". Sans ça, aucune alerte ne te parviendra.

2. **Premier run pour remplir l'état.** Pour éviter de te spammer avec
   *tous* les articles existants comme s'ils étaient nouveaux, le code
   ne déclenche pas d'alerte au premier run — il enregistre juste la liste
   actuelle comme baseline. Tu peux le déclencher manuellement :

   ```bash
   aws lambda invoke \
     --function-name site-brand-monitor-monitor \
     --region eu-west-3 \
     /tmp/out.json && cat /tmp/out.json
   ```

   Tu devrais voir `{"status": "first_run", "count": <nombre>}`.

3. **Vérifie les logs si tu veux.** Les exécutions sont loggées dans
   CloudWatch :
   ```bash
   aws logs tail /aws/lambda/site-brand-monitor-monitor \
     --region eu-west-3 --follow
   ```

À partir de là, le Lambda tourne tout seul toutes les 4 heures et
n'envoie un email que quand de nouveaux articles apparaissent.

## Réglages courants

**Changer la fréquence.** Édite `schedule_expression` dans
`terraform.tfvars`, puis `terraform apply`. Quelques exemples :
- `"rate(1 hour)"` — toutes les heures
- `"rate(2 hours)"` — toutes les 2 heures
- `"rate(6 hours)"` — toutes les 6 heures
- `"cron(0 7,12,18 * * ? *)"` — à 7h, 12h et 18h UTC tous les jours

**Surveiller une autre marque.** Change `site_url` dans
`terraform.tfvars`, puis `terraform apply`. ⚠️ Le state DynamoDB
est partagé — pour repartir de zéro, supprime l'item ou change la
variable `STATE_KEY` dans `lambda/handler.py`.

**Recevoir les alertes sur une autre adresse.** Change `alert_email`
puis `terraform apply`. Tu recevras un nouveau mail de confirmation à
valider.

## Désinstallation

```bash
cd terraform
terraform destroy
```

Tape `yes`, et tout (Lambda, table, topic, règle, rôle, logs) est
supprimé. Aucun coût résiduel.

## Si quelque chose ne marche pas

**"No products extracted" dans les logs CloudWatch.** Le code de
parsing s'attend à un `<script id="__NEXT_DATA__">` dans la page.
Si le site a changé sa structure (ou utilise un anti-bot), il faudra
adapter `extract_products` dans `lambda/handler.py`. Le code est
volontairement défensif : tant qu'aucun produit n'est trouvé, l'état
n'est PAS mis à jour, donc tu ne perdras rien — le prochain run
réessaiera.

**Email pas reçu.** Vérifie que tu as bien confirmé l'abonnement SNS,
et regarde les spams : SNS envoie depuis `no-reply@sns.amazonaws.com`.

**Erreur d'authentification AWS.** Vérifie ton profil AWS CLI :
`aws sts get-caller-identity --region eu-west-3`.
