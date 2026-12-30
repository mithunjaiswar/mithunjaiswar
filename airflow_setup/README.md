# Airflow DAG run karna (Claude cloud session se)

Chrome ki jagah ye Airflow ki API use karta hai. Ye wahi kaam karta hai jo UI mein **Trigger** button karta hai.

## Kaise kaam karta hai
1. Tumhara Airflow username/password `https://af.everestfleet.com/auth/token` pe bheja jaata hai, aur wahan se ek **token** milta hai.
2. Wahi token har API call mein jaata hai:
   - DAG list: `GET /api/v2/dags`
   - DAG chalana: `POST /api/v2/dags/<dag_id>/dagRuns`
   - Run ka status: `GET /api/v2/dags/<dag_id>/dagRuns`

## Setup (ek baar)
1. Is folder ki `af.sh` file apne repo mein rakho.
2. Apna Airflow login session mein environment variable bana ke do:
   - `AF_USER` = tumhara Airflow username
   - `AF_PASS` = tumhara Airflow password
   - Password chat mein paste mat karna, aur kisi file mein commit mat karna.
3. Agar network block kare, toh environment ke allowed hosts mein `af.everestfleet.com` add karwana.

## Use
```
bash af.sh login                        # token lo
bash af.sh list collections             # "collections" naam wale DAG dekho
bash af.sh trigger collections_calling_data   # DAG chalao
bash af.sh runs collections_calling_data      # last 5 runs ka status
```

## Dhyan rakho
- Sirf wahi DAG chalao jo tumhare hain, ya jinke liye owner ne haan boli ho.
- Token kuch der baad expire hota hai. Error aaye toh dubara `bash af.sh login` chalao.
