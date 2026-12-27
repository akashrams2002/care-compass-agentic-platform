Care H1
python -c "import json; from app.main import process_explanation_request; f=open('input/sample_care_h1.json',encoding='utf-8'); p=json.load(f); f.close(); r=process_explanation_request(p); print(json.dumps(r,indent=2,ensure_ascii=False))"

Device M4
python -c "import json; from app.main import process_explanation_request; f=open('input/sample_device_m4.json',encoding='utf-8'); p=json.load(f); f.close(); r=process_explanation_request(p); print(json.dumps(r,indent=2,ensure_ascii=False))"

python -m pytest -v