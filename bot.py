from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes
import requests
import pandas as pd
import ta
from datetime import datetime
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

TOKEN = ""
TWELVE_API_KEY = ""

# Configuration email
EMAIL_EXPEDITEUR = ""
EMAIL_MOT_DE_PASSE = ""
EMAIL_DESTINATAIRE = ""

# Paires surveillées automatiquement
PAIRES_AUTO = ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD"]

chats_actifs = {}
historique_signaux = {}
objectifs_risque = {}
paires_custom = {}

MENU = (
    "Bonjour ! Je suis votre bot Forex 📈\n\n"
    "Voici les commandes disponibles :\n\n"
    "💱 /prix EUR/USD — Prix en temps réel\n"
    "📊 /signal EUR/USD — Analyse RSI + MACD + Bollinger\n"
    "🔍 /paires — Paires surveillées\n"
    "➕ /ajouterpaire EUR/USD — Ajouter une paire\n"
    "🗑️ /supprimerpaire EUR/USD — Supprimer une paire\n"
    "📋 /historique — 20 derniers signaux\n"
    "🧪 /backtest EUR/USD — Test sur 90 jours\n"
    "🧪 /backtest ALL — Test toutes les paires\n"
    "⚖️ /setrisk EUR/USD ACHAT 1.0850 1.0900 1.0800\n"
    "🎯 /mesobjectifs — Objectifs actifs\n"
    "📧 /testemail — Tester l'envoi email\n"
    "🔔 /alerte EUR/USD 30 — Alertes automatiques\n"
    "🛑 /stopalerte EUR/USD — Désactiver une alerte\n"
    "❓ /aide — Revoir ce menu"
)

def envoyer_email(sujet, contenu):
    try:
        msg = MIMEMultipart()
        msg["From"] = EMAIL_EXPEDITEUR
        msg["To"] = EMAIL_DESTINATAIRE
        msg["Subject"] = sujet
        msg.attach(MIMEText(contenu, "plain"))
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as serveur:
            serveur.login(EMAIL_EXPEDITEUR, EMAIL_MOT_DE_PASSE)
            serveur.sendmail(EMAIL_EXPEDITEUR, EMAIL_DESTINATAIRE, msg.as_string())
        return True
    except Exception as e:
        print(f"Erreur email : {e}")
        return False

def sauvegarder_signal(chat_id, paire, recommandation, prix_actuel):
    if chat_id not in historique_signaux:
        historique_signaux[chat_id] = []
    historique_signaux[chat_id].append({
        "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "paire": paire,
        "recommandation": recommandation,
        "prix": prix_actuel
    })
    if len(historique_signaux[chat_id]) > 20:
        historique_signaux[chat_id].pop(0)

def get_paires(chat_id):
    paires = list(PAIRES_AUTO)
    if chat_id in paires_custom:
        for p in paires_custom[chat_id]:
            if p not in paires:
                paires.append(p)
    return paires

def analyser(paire, chat_id=None):
    url = f"https://api.twelvedata.com/time_series?symbol={paire}&interval=1h&outputsize=50&apikey={TWELVE_API_KEY}"
    response = requests.get(url).json()

    if "values" not in response:
        return None

    df = pd.DataFrame(response["values"])
    df["close"] = pd.to_numeric(df["close"])
    df = df.iloc[::-1]

    df["rsi"] = ta.momentum.RSIIndicator(df["close"], window=14).rsi()
    df["ma20"] = df["close"].rolling(window=20).mean()

    macd = ta.trend.MACD(df["close"])
    df["macd"] = macd.macd()
    df["macd_signal"] = macd.macd_signal()

    bb = ta.volatility.BollingerBands(df["close"], window=20)
    df["bb_high"] = bb.bollinger_hband()
    df["bb_low"] = bb.bollinger_lband()

    rsi = round(df["rsi"].iloc[-1], 2)
    ma20 = round(df["ma20"].iloc[-1], 5)
    prix_actuel = round(df["close"].iloc[-1], 5)
    macd_val = round(df["macd"].iloc[-1], 5)
    macd_sig = round(df["macd_signal"].iloc[-1], 5)
    bb_high = round(df["bb_high"].iloc[-1], 5)
    bb_low = round(df["bb_low"].iloc[-1], 5)

    if rsi < 35:
        signal_rsi = "Survendu → ACHAT"
        recommandation = "✅ ACHETER"
    elif rsi > 65:
        signal_rsi = "Suracheté → VENTE"
        recommandation = "❌ VENDRE"
    else:
        signal_rsi = "Neutre"
        recommandation = "⏳ ATTENDRE"

    signal_macd = "Haussier" if macd_val > macd_sig else "Baissier"

    if prix_actuel < bb_low:
        signal_bb = "Sous la bande basse → ACHAT"
    elif prix_actuel > bb_high:
        signal_bb = "Au dessus bande haute → VENTE"
    else:
        signal_bb = "Dans les bandes"

    tendance = "Haussière" if prix_actuel > ma20 else "Baissière"

    if chat_id:
        sauvegarder_signal(chat_id, paire, recommandation, prix_actuel)

    return (
        f"📊 Signal {paire} :\n"
        f"💱 Prix actuel : {prix_actuel}\n"
        f"📈 Tendance : {tendance}\n\n"
        f"🔵 RSI : {rsi} — {signal_rsi}\n"
        f"📌 Moyenne Mobile : {ma20}\n"
        f"⚡ MACD : {signal_macd}\n"
        f"📉 Bollinger Bas : {bb_low}\n"
        f"📈 Bollinger Haut : {bb_high}\n"
        f"🎯 Bollinger : {signal_bb}\n\n"
        f"{recommandation}"
    )

def signal_fort(paire):
    url = f"https://api.twelvedata.com/time_series?symbol={paire}&interval=1h&outputsize=50&apikey={TWELVE_API_KEY}"
    response = requests.get(url).json()

    if "values" not in response:
        return False

    df = pd.DataFrame(response["values"])
    df["close"] = pd.to_numeric(df["close"])
    df = df.iloc[::-1]
    df["rsi"] = ta.momentum.RSIIndicator(df["close"], window=14).rsi()

    macd = ta.trend.MACD(df["close"])
    df["macd"] = macd.macd()
    df["macd_signal"] = macd.macd_signal()

    bb = ta.volatility.BollingerBands(df["close"], window=20)
    df["bb_high"] = bb.bollinger_hband()
    df["bb_low"] = bb.bollinger_lband()

    rsi = df["rsi"].iloc[-1]
    macd_val = df["macd"].iloc[-1]
    macd_sig = df["macd_signal"].iloc[-1]
    prix = df["close"].iloc[-1]
    bb_low = df["bb_low"].iloc[-1]
    bb_high = df["bb_high"].iloc[-1]

    signal_achat = rsi < 35 and macd_val > macd_sig and prix < bb_low
    signal_vente = rsi > 65 and macd_val < macd_sig and prix > bb_high

    return signal_achat or signal_vente

def faire_backtest(paire):
    url = f"https://api.twelvedata.com/time_series?symbol={paire}&interval=4h&outputsize=540&apikey={TWELVE_API_KEY}"
    response = requests.get(url).json()

    if "values" not in response:
        return None

    df = pd.DataFrame(response["values"])
    df["close"] = pd.to_numeric(df["close"])
    df = df.iloc[::-1].reset_index(drop=True)

    df["rsi"] = ta.momentum.RSIIndicator(df["close"], window=14).rsi()

    macd = ta.trend.MACD(df["close"])
    df["macd"] = macd.macd()
    df["macd_signal"] = macd.macd_signal()

    bb = ta.volatility.BollingerBands(df["close"], window=20)
    df["bb_high"] = bb.bollinger_hband()
    df["bb_low"] = bb.bollinger_lband()

    total_signaux = 0
    signaux_corrects = 0
    signaux_achat = 0
    signaux_vente = 0

    for i in range(30, len(df) - 10):
        rsi = df["rsi"].iloc[i]
        macd_val = df["macd"].iloc[i]
        macd_sig = df["macd_signal"].iloc[i]
        prix_entree = df["close"].iloc[i]
        prix_futur = df["close"].iloc[i + 10]
        bb_low = df["bb_low"].iloc[i]
        bb_high = df["bb_high"].iloc[i]

        signal_achat = rsi < 35 and macd_val > macd_sig and prix_entree < bb_low
        signal_vente = rsi > 65 and macd_val < macd_sig and prix_entree > bb_high

        if signal_achat:
            total_signaux += 1
            signaux_achat += 1
            if prix_futur > prix_entree:
                signaux_corrects += 1
        elif signal_vente:
            total_signaux += 1
            signaux_vente += 1
            if prix_futur < prix_entree:
                signaux_corrects += 1

    if total_signaux == 0:
        return None

    taux_reussite = round((signaux_corrects / total_signaux) * 100, 1)
    return {
        "total": total_signaux,
        "corrects": signaux_corrects,
        "achat": signaux_achat,
        "vente": signaux_vente,
        "taux": taux_reussite
    }

async def verifier_objectifs(context: ContextTypes.DEFAULT_TYPE):
    for chat_id, objectifs in list(objectifs_risque.items()):
        for paire, obj in list(objectifs.items()):
            url = f"https://api.twelvedata.com/price?symbol={paire}&apikey={TWELVE_API_KEY}"
            response = requests.get(url).json()

            if "price" not in response:
                continue

            prix_actuel = float(response["price"])
            sl = obj["stop_loss"]
            tp = obj["take_profit"]
            direction = obj["direction"]

            atteint = False
            message_alerte = ""

            if direction == "ACHAT":
                if prix_actuel <= sl:
                    message_alerte = f"🔴 STOP LOSS atteint sur {paire} !\n💱 Prix : {prix_actuel}\n🛑 SL : {sl}\n❌ Position fermée en perte."
                    atteint = True
                elif prix_actuel >= tp:
                    message_alerte = f"🟢 TAKE PROFIT atteint sur {paire} !\n💱 Prix : {prix_actuel}\n🎯 TP : {tp}\n✅ Position fermée en profit !"
                    atteint = True
            elif direction == "VENTE":
                if prix_actuel >= sl:
                    message_alerte = f"🔴 STOP LOSS atteint sur {paire} !\n💱 Prix : {prix_actuel}\n🛑 SL : {sl}\n❌ Position fermée en perte."
                    atteint = True
                elif prix_actuel <= tp:
                    message_alerte = f"🟢 TAKE PROFIT atteint sur {paire} !\n💱 Prix : {prix_actuel}\n🎯 TP : {tp}\n✅ Position fermée en profit !"
                    atteint = True

            if atteint:
                await context.bot.send_message(chat_id=chat_id, text=message_alerte)
                envoyer_email(f"Bot Forex — Alerte {paire}", message_alerte)
                del objectifs_risque[chat_id][paire]

async def envoyer_alerte_unique(context: ContextTypes.DEFAULT_TYPE, chat_id: int, paire: str):
    if signal_fort(paire):
        message = analyser(paire, chat_id)
        if message:
            await context.bot.send_message(chat_id=chat_id, text=message)
            envoyer_email(f"Bot Forex — Signal {paire}", message)

async def surveiller_toutes_paires(context: ContextTypes.DEFAULT_TYPE):
    for chat_id in chats_actifs:
        for paire in get_paires(chat_id):
            if signal_fort(paire):
                message = analyser(paire, chat_id)
                if message:
                    texte = f"🚨 Signal fort détecté !\n\n{message}"
                    await context.bot.send_message(chat_id=chat_id, text=texte)
                    envoyer_email(f"Bot Forex — Signal fort {paire}", texte)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    if chat_id not in chats_actifs:
        chats_actifs[chat_id] = {}
    await update.message.reply_text(MENU)

async def aide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(MENU)

async def testemail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ Envoi de l'email de test...")
    succes = envoyer_email(
        "Bot Forex — Test de connexion",
        f"Bonjour !\n\nVotre bot Forex est bien connecté à votre email.\nDate : {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\nVous recevrez désormais les alertes importantes par email."
    )
    if succes:
        await update.message.reply_text("✅ Email de test envoyé avec succès !\nVérifiez votre boîte de réception.")
    else:
        await update.message.reply_text("❌ Erreur lors de l'envoi. Vérifiez vos identifiants Gmail dans le code.")

async def paires(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    toutes = get_paires(chat_id)
    base = "\n".join([f"• {p}" for p in PAIRES_AUTO])
    custom = paires_custom.get(chat_id, [])
    message = f"🔍 Paires de base :\n{base}\n"
    if custom:
        custom_liste = "\n".join([f"• {p} ✨" for p in custom])
        message += f"\n➕ Vos paires personnalisées :\n{custom_liste}\n"
    message += f"\nTotal : {len(toutes)} paires surveillées"
    await update.message.reply_text(message)

async def ajouterpaire(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Utilisez : /ajouterpaire EUR/USD")
        return
    paire = context.args[0].upper()
    chat_id = update.message.chat_id
    url = f"https://api.twelvedata.com/price?symbol={paire}&apikey={TWELVE_API_KEY}"
    response = requests.get(url).json()
    if "price" not in response:
        await update.message.reply_text(f"❌ Paire {paire} introuvable.\nVérifiez le format. Exemples : EUR/USD, GBP/JPY")
        return
    if chat_id not in paires_custom:
        paires_custom[chat_id] = []
    if paire in PAIRES_AUTO or paire in paires_custom[chat_id]:
        await update.message.reply_text(f"⚠️ {paire} est déjà dans votre liste !")
        return
    paires_custom[chat_id].append(paire)
    await update.message.reply_text(f"✅ {paire} ajoutée !\nTapez /paires pour voir votre liste complète.")

async def supprimerpaire(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Utilisez : /supprimerpaire EUR/USD")
        return
    paire = context.args[0].upper()
    chat_id = update.message.chat_id
    if paire in PAIRES_AUTO:
        await update.message.reply_text(f"⚠️ {paire} est une paire de base — elle ne peut pas être supprimée.")
        return
    if chat_id not in paires_custom or paire not in paires_custom[chat_id]:
        await update.message.reply_text(f"❌ {paire} n'est pas dans votre liste personnalisée.")
        return
    paires_custom[chat_id].remove(paire)
    await update.message.reply_text(f"🗑️ {paire} supprimée de votre liste !")

async def historique(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    if chat_id not in historique_signaux or len(historique_signaux[chat_id]) == 0:
        await update.message.reply_text("Aucun signal enregistré pour l'instant.")
        return
    messages = ["📋 Historique des 20 derniers signaux :\n"]
    for s in reversed(historique_signaux[chat_id]):
        messages.append(
            f"🕐 {s['date']}\n"
            f"💱 {s['paire']} — {s['prix']}\n"
            f"{s['recommandation']}\n"
            f"―――――――――――――"
        )
    await update.message.reply_text("\n".join(messages))

async def setrisk(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 5:
        await update.message.reply_text(
            "Utilisez :\n/setrisk EUR/USD ACHAT 1.0850 1.0900 1.0800\n\n"
            "Format : /setrisk PAIRE DIRECTION ENTREE TAKEPROFIT STOPLOSS"
        )
        return
    paire = context.args[0].upper()
    direction = context.args[1].upper()
    if direction not in ["ACHAT", "VENTE"]:
        await update.message.reply_text("La direction doit être ACHAT ou VENTE")
        return
    try:
        entree = float(context.args[2])
        take_profit = float(context.args[3])
        stop_loss = float(context.args[4])
    except ValueError:
        await update.message.reply_text("Les prix doivent être des nombres.")
        return
    chat_id = update.message.chat_id
    if chat_id not in objectifs_risque:
        objectifs_risque[chat_id] = {}
    objectifs_risque[chat_id][paire] = {
        "direction": direction,
        "entree": entree,
        "take_profit": take_profit,
        "stop_loss": stop_loss,
        "date": datetime.now().strftime("%d/%m/%Y %H:%M")
    }
    if direction == "ACHAT":
        risque = round(abs(entree - stop_loss), 5)
        recompense = round(abs(take_profit - entree), 5)
    else:
        risque = round(abs(stop_loss - entree), 5)
        recompense = round(abs(entree - take_profit), 5)
    ratio = round(recompense / risque, 2) if risque > 0 else 0
    await update.message.reply_text(
        f"✅ Objectif de risque défini pour {paire} !\n\n"
        f"📊 Direction : {direction}\n"
        f"💱 Entrée : {entree}\n"
        f"🎯 Take Profit : {take_profit}\n"
        f"🛑 Stop Loss : {stop_loss}\n\n"
        f"📐 Risque : {risque}\n"
        f"💰 Récompense : {recompense}\n"
        f"⚖️ Ratio R/R : 1:{ratio}\n\n"
        f"🔔 Alerte Telegram + Email quand SL ou TP atteint !"
    )

async def mesobjectifs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    if chat_id not in objectifs_risque or len(objectifs_risque[chat_id]) == 0:
        await update.message.reply_text("Aucun objectif actif.\nUtilisez /setrisk pour en définir un.")
        return
    messages = ["📋 Vos objectifs actifs :\n"]
    for paire, obj in objectifs_risque[chat_id].items():
        messages.append(
            f"💱 {paire} — {obj['direction']}\n"
            f"   Entrée : {obj['entree']}\n"
            f"   🎯 TP : {obj['take_profit']}\n"
            f"   🛑 SL : {obj['stop_loss']}\n"
            f"   📅 {obj['date']}\n"
            f"―――――――――――――"
        )
    await update.message.reply_text("\n".join(messages))

async def backtest(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Utilisez : /backtest EUR/USD ou /backtest ALL")
        return
    arg = context.args[0].upper()
    chat_id = update.message.chat_id
    if arg == "ALL":
        await update.message.reply_text("⏳ Analyse de toutes les paires sur 90 jours...\nPatientez environ 30 secondes.")
        toutes = get_paires(chat_id)
        resultats = [(p, faire_backtest(p)) for p in toutes]
        resultats_valides = [(p, r) for p, r in resultats if r is not None]
        resultats_valides.sort(key=lambda x: x[1]["taux"], reverse=True)
        lignes = ["📊 Backtest ALL — 90 derniers jours :\n"]
        for paire, r in resultats_valides:
            emoji = "🟢" if r["taux"] >= 60 else "🟡" if r["taux"] >= 45 else "🔴"
            lignes.append(f"{emoji} {paire}\n   Signaux : {r['total']} | Corrects : {r['corrects']} | Taux : {r['taux']}%\n")
        sans_signaux = [p for p, r in resultats if r is None]
        if sans_signaux:
            lignes.append(f"⚫ Aucun signal : {', '.join(sans_signaux)}")
        if resultats_valides:
            lignes.append(f"\n🏆 Meilleure paire : {resultats_valides[0][0]}")
        lignes.append("\n⚠️ Le backtest est indicatif.")
        await update.message.reply_text("\n".join(lignes))
    else:
        paire = arg
        await update.message.reply_text(f"⏳ Analyse des 90 derniers jours pour {paire}...")
        resultat = faire_backtest(paire)
        if not resultat:
            await update.message.reply_text("Aucun signal fort détecté.\nEssayez : /backtest ALL")
            return
        evaluation = "🟢 Bonne stratégie" if resultat["taux"] >= 60 else "🟡 Stratégie moyenne" if resultat["taux"] >= 45 else "🔴 Stratégie à améliorer"
        await update.message.reply_text(
            f"📊 Backtest {paire} — 90 derniers jours :\n\n"
            f"📈 Total signaux : {resultat['total']}\n"
            f"✅ ACHAT : {resultat['achat']}\n"
            f"❌ VENTE : {resultat['vente']}\n"
            f"🎯 Corrects : {resultat['corrects']}\n\n"
            f"📉 Taux de réussite : {resultat['taux']}%\n"
            f"{evaluation}\n\n"
            f"⚠️ Le backtest est indicatif."
        )

async def prix(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Utilisez : /prix EUR/USD")
        return
    paire = context.args[0].upper()
    url = f"https://api.twelvedata.com/price?symbol={paire}&apikey={TWELVE_API_KEY}"
    response = requests.get(url).json()
    if "price" in response:
        await update.message.reply_text(f"💱 {paire} : {response['price']}")
    else:
        await update.message.reply_text("Paire introuvable. Exemple : EUR/USD")

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Utilisez : /signal EUR/USD")
        return
    paire = context.args[0].upper()
    chat_id = update.message.chat_id
    message = analyser(paire, chat_id)
    if message:
        await update.message.reply_text(message)
    else:
        await update.message.reply_text("Paire introuvable. Exemple : EUR/USD")

async def alerte(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) < 2:
        await update.message.reply_text(
            "Utilisez : /alerte EUR/USD 30\n"
            "Exemples :\n"
            "/alerte EUR/USD 30 — toutes les 30 min\n"
            "/alerte EUR/USD 60 — toutes les heures\n"
            "/alerte EUR/USD 240 — toutes les 4 heures"
        )
        return
    paire = context.args[0].upper()
    try:
        intervalle = int(context.args[1]) * 60
    except ValueError:
        await update.message.reply_text("L'intervalle doit être un nombre.")
        return
    chat_id = update.message.chat_id
    if chat_id not in chats_actifs:
        chats_actifs[chat_id] = {}
    jobs = context.job_queue.get_jobs_by_name(f"{chat_id}_{paire}")
    for job in jobs:
        job.schedule_removal()
    context.job_queue.run_repeating(
        lambda ctx, c=chat_id, p=paire: envoyer_alerte_unique(ctx, c, p),
        interval=intervalle,
        first=10,
        name=f"{chat_id}_{paire}"
    )
    chats_actifs[chat_id][paire] = intervalle
    minutes = intervalle // 60
    await update.message.reply_text(f"✅ Alerte activée pour {paire} toutes les {minutes} minutes !")

async def stopalerte(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Utilisez : /stopalerte EUR/USD")
        return
    paire = context.args[0].upper()
    chat_id = update.message.chat_id
    jobs = context.job_queue.get_jobs_by_name(f"{chat_id}_{paire}")
    for job in jobs:
        job.schedule_removal()
    if chat_id in chats_actifs and paire in chats_actifs[chat_id]:
        del chats_actifs[chat_id][paire]
        await update.message.reply_text(f"🛑 Alerte désactivée pour {paire}")
    else:
        await update.message.reply_text(f"Aucune alerte active pour {paire}")

app = ApplicationBuilder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("aide", aide))
app.add_handler(CommandHandler("paires", paires))
app.add_handler(CommandHandler("ajouterpaire", ajouterpaire))
app.add_handler(CommandHandler("supprimerpaire", supprimerpaire))
app.add_handler(CommandHandler("historique", historique))
app.add_handler(CommandHandler("backtest", backtest))
app.add_handler(CommandHandler("setrisk", setrisk))
app.add_handler(CommandHandler("mesobjectifs", mesobjectifs))
app.add_handler(CommandHandler("testemail", testemail))
app.add_handler(CommandHandler("prix", prix))
app.add_handler(CommandHandler("signal", signal))
app.add_handler(CommandHandler("alerte", alerte))
app.add_handler(CommandHandler("stopalerte", stopalerte))

# Surveillance automatique toutes les heures
app.job_queue.run_repeating(surveiller_toutes_paires, interval=3600, first=15)

# Vérification des objectifs toutes les 5 minutes
app.job_queue.run_repeating(verifier_objectifs, interval=300, first=20)

print("Bot démarré avec menu au démarrage...")
app.run_polling()