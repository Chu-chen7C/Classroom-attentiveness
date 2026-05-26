"""Quick check /api/attention/review JSON shape."""
from app import create_app
from app.database import execute_query, execute_one
from app.utils.auth import generate_token

app, _ = create_app()
teacher = execute_one("SELECT TOP 1 id, username, role FROM Users WHERE role='teacher'")
token = generate_token(teacher['id'], teacher['username'], teacher['role'])
cid = execute_query(
    "SELECT TOP 1 classroom_id FROM AttentionData GROUP BY classroom_id ORDER BY COUNT(*) DESC"
)[0]['classroom_id']

with app.test_client() as client:
    client.set_cookie('access_token', token)
    r = client.get(f'/api/attention/review/{cid}?days=30')
    print('status', r.status_code)
    if r.status_code != 200:
        print(r.get_data(as_text=True)[:800])
    else:
        data = r.get_json()
        print('sessions', len(data.get('sessions', [])))
        if data.get('sessions'):
            s0 = data['sessions'][0]
            print('avgScore', s0.get('avgScore'), type(s0.get('avgScore')))
            if s0.get('timeline'):
                t = s0['timeline'][0]
                print('timeline start_time', t.get('start_time'), type(t.get('start_time')))
                print('timeline attention_score', t.get('attention_score'), type(t.get('attention_score')))
            if s0.get('students'):
                print('student[0]', s0['students'][0])
