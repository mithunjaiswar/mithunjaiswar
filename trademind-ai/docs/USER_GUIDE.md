# TradeMind AI: simple guide

## 1. App chalu karna
1. Python 3.11+ aur Node.js 22+ install karein (sirf ek baar).
2. Windows par `start.bat` double-click karein. Mac/Linux par `./start.sh` chalayein.
3. Browser mein http://localhost:8000 kholein aur apna account banayein. Isi computer par setup code nahi chahiye; doosre device ya Docker se kholne par code server ke log mein dikhta hai.
4. Pehli baar app NSE se 3 saal ka data download karta hai. Isme kai minute lagte hain; progress **Settings → System health** mein dikhta hai.

### Mac par double-click se kholna
Ek baar `bash start.sh icon` chalayein. Desktop par **TradeMind** aur **TradeMind Phone** ban jayenge. App ka folder hatayein to ise dobara chalayein.

### Phone par dekhna (same Wi-Fi)
Mac/Linux par `./start.sh phone` chalayein aur dikhaya gaya QR code phone se scan karein. Pehle computer par account bana lein. Ye sirf ghar ke Wi-Fi par karein; computer on rehna chahiye.

## 2. Pehle Demo dekhein
Upar **Demo** button dabayein. Imaginary portfolio aata hai, lekin prices asli purane NSE prices hain. Demo aur aapka real data kabhi mix nahi hota.

## 3. Apna portfolio laana
**Settings → Import**
1. Broker ki website se **tradebook** CSV/Excel download karein.
2. File chunein → **Preview** → sab sahi lage to **Import**.
3. **Holdings** file bhi daalein: app dono ko mila kar farq dikhata hai.
4. Deposit/withdrawal **My Portfolio** mein add karein, tabhi XIRR aur cash sahi aata hai.

Contract note PDF bhi chalta hai (password ho to box mein daalein). Preview ko PDF se zaroor milayein.

### INDmoney jodna
1. Demo mode band karein, phir **Settings → Brokers → INDmoney** kholein.
2. **Get access token** link se indstocks.com par login karein aur token banayein.
3. Token app mein paste karein → **Save** → **Sync now**. Token kisi ko, chat mein bhi, na dein.
4. Live prices chahiye to **Use for live prices** on karein.

Token agle din subah 7 baje expire hota hai; tab **New token** se naya daalein. Sync sirf aaj ke trades laata hai, isliye purane trades ke liye ek baar tradebook import karein.

Wahi file dobara daalne par duplicate trade nahi bante.

## 4. Roz ka istemal
| Kab | Kya dekhein |
|---|---|
| Subah | Reports → pre-market brief, Economic Calendar |
| Trade se pehle | Risk Management → position size calculator |
| Shaam (lagbhag 7 baje ke baad) | Overview; NSE ka naya data khud aata hai |
| Weekend | Trading Journal → This week |

App band ho to automation nahi chalti. Agli baar kholne par chhoota hua data khud aa jaata hai.

## 5. Yaad rakhein
- Prices **din ke ant ke** hain, live nahi (jab tak INDmoney ya Kite live prices on na hon). Screen par hamesha date aur source likha hota hai.
- "—" ka matlab data uplabdh nahi hai. Ye zero nahi hai.
- Signals aur backtest padhai ke liye hain, profit ki guarantee nahi.
- F&O ka hisaab alag rehta hai (**Open Positions** aur **Profit and Loss**), equity total mein nahi judta.
- App koi order nahi bhej sakta.

## 6. Suraksha
- **Settings → Security** mein authenticator (2-step login) on karein.
- **Settings → Backup** se har hafte encrypted backup lein. Passphrase bhool gaye to backup nahi khulega.
- `data` folder aur `.env` file kisi ko na dein.
