"""Small Decisions HTTP client. No credential discovery until a live run."""
import base64
import copy
import io
import json
import math
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

ENDPOINT='https://api.openai.com/v1/decisions'
MODEL='gpt-6-luna'
MAX_IMAGE_BYTES=4*1024*1024  # Local policy, not an asserted API limit.
MAX_REQUEST_BYTES=8*1024*1024
PRICE_PER_MILLION=.10


def load_key():
    key=os.environ.get('OPENAI_API_KEY','').strip()
    if not key:
        try: key=(Path.home()/'.config/openai/key').read_text().strip()
        except FileNotFoundError: pass
        except OSError: raise RuntimeError('Cannot read ~/.config/openai/key') from None
    if not key:
        raise RuntimeError('Missing OpenAI API key: set OPENAI_API_KEY or put it in ~/.config/openai/key. No API request was sent.')
    if any(c.isspace() for c in key): raise RuntimeError('OpenAI API key contains whitespace; check its runtime source.')
    return key


def encode_image(path, cap=MAX_IMAGE_BYTES):
    from PIL import Image
    path=Path(path)
    if path.stat().st_size > cap: raise ValueError('Image exceeds local 4 MiB cap')
    data=path.read_bytes()
    with Image.open(io.BytesIO(data)) as img:
        if img.format != 'JPEG': raise ValueError('Client accepts JPEG only')
        if img.width*img.height > 20_000_000: raise ValueError('Image exceeds local pixel cap')
        img.verify()
    return 'data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii')


def questions(catalogue):
    options=[{'value':x['name'],'description':x.get('text_prompt') or x['name']}
             for x in catalogue if x['name']!='gripper']
    return [
        dict(type='predicate',name='flask_on_table',instructions='Is the culture flask resting on the table? A flask held above the table does not count.'),
        dict(type='predicate',name='pink_cap_on',instructions="Is the culture flask's pink cap on its neck? A cap lying separately does not count. This asks visible attachment, not sterility or tightness."),
        dict(type='choice',name='closest_object',instructions='Which labelled object is closest to the gripper in this image? Compare Euclidean distance between the centres of tight axis-aligned bounding boxes in image pixels, not physical 3D distance. Exclude the gripper itself.',choices=options),
        dict(type='score',name='visual_proximity',instructions='Rate visual proximity of the gripper to the culture flask. Divide image distance between their bounding-box centres by the longest side of the flask bounding box. This is an image-space attention cue, not collision clearance.',levels=[
            dict(label='Far',description='Distance is at least 2 flask lengths.'),
            dict(label='Near',description='Distance is at least 1 but less than 2 flask lengths.'),
            dict(label='Very near',description='Distance is less than 1 flask length.')]),
        dict(type='predicate',name='blue_cap_visible',instructions='Is a blue bottle or flask cap visibly identifiable in this image? Blue cables and other blue objects do not count.'),
        dict(type='predicate',name='gripper_holding_flask',instructions='Is the robot gripper visibly holding a culture flask between its jaws? A separate flask resting on the table does not count.'),
        dict(type='predicate',name='petri_dish_visible',instructions='Is a Petri dish visibly identifiable on the table in this image?'),
        dict(type='predicate',name='flask_visible',instructions='Is a culture flask visibly identifiable in this image? This asks visible identification, not whether an unseen or transparent flask could physically be present.')]


def build_request(image_path, catalogue, with_image=True):
    content=[dict(type='input_text',text='Evaluate the current robot bench observation. Use only the supplied evidence; object names describe identities, not current state.')]
    if with_image: content.append(dict(type='input_image',image_url=encode_image(image_path)))
    request=dict(model=MODEL,input=[dict(role='user',content=content)],questions=questions(catalogue))
    validate_request(request)
    return request


def wire_bytes(request):
    return json.dumps(request,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')


def validate_request(r):
    if set(r)!={'model','input','questions'} or r['model']!=MODEL: raise ValueError('Unexpected request fields/model')
    if not r['input'] or not r['questions']: raise ValueError('Empty input/questions')
    for msg in r['input']:
        if set(msg)!={'role','content'} or msg['role']!='user': raise ValueError('Only user messages supported')
        for part in msg['content']:
            if part.get('type')=='input_text':
                if set(part)!={'type','text'} or not isinstance(part['text'],str): raise ValueError('Invalid text')
            elif part.get('type')=='input_image':
                if set(part)!={'type','image_url'} or not part['image_url'].startswith('data:image/jpeg;base64,'): raise ValueError('Inline JPEG required')
                data=base64.b64decode(part['image_url'].split(',',1)[1],validate=True)
                if not data.startswith(b'\xff\xd8') or len(data)>MAX_IMAGE_BYTES: raise ValueError('Invalid/oversized JPEG')
            else: raise ValueError('Unsupported content')
    names=[]
    for q in r['questions']:
        kind=q['type']; names.append(q['name'])
        if not q['name'] or not isinstance(q['instructions'],str): raise ValueError('Invalid question')
        extra={'predicate':set(),'choice':{'choices'},'score':{'levels'}}.get(kind)
        if extra is None or set(q)!={'type','name','instructions'}|extra: raise ValueError('Invalid question fields')
        if kind=='choice':
            values=[x['value'] for x in q['choices']]
            if not 2<=len(values)<=255 or len(values)!=len(set(values)): raise ValueError('Invalid choices')
        if kind=='score' and len(q['levels'])<2: raise ValueError('Need ordered levels')
    if len(names)!=len(set(names)): raise ValueError('Duplicate question names')
    if len(wire_bytes(r))>MAX_REQUEST_BYTES: raise ValueError('Request exceeds local 8 MiB cap')


def estimate_tokens(r):
    """Explicit heuristic, NOT the undocumented gpt-6-luna image tokenizer."""
    from PIL import Image
    text=copy.deepcopy(r); patches=0
    for msg in text['input']:
        kept=[]
        for part in msg['content']:
            if part['type']=='input_image':
                with Image.open(io.BytesIO(base64.b64decode(part['image_url'].split(',',1)[1]))) as im:
                    patches+=math.ceil(im.width/32)*math.ceil(im.height/32)
            else: kept.append(part)
        msg['content']=kept
    text_est=math.ceil(len(wire_bytes(text))/4)
    return dict(input_tokens_estimate=text_est+patches,text_tokens_estimate=text_est,
                image_32px_patches=patches,sensitivity_range=[text_est+patches,text_est+3*patches],
                method='UTF-8 JSON bytes / 4 + one token per 32x32 image patch; image sensitivity 1-3 tokens/patch. Uncalibrated; not a billing bound.')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


def call(r,key,timeout=60):
    validate_request(r)
    request=urllib.request.Request(ENDPOINT,data=wire_bytes(r),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
    start=time.perf_counter()
    try:
        with urllib.request.build_opener(NoRedirect).open(request,timeout=timeout) as response:
            raw=response.read(4*1024*1024+1)
            rate_headers={k:v for k,v in response.headers.items() if k.lower()=='retry-after' or k.lower().startswith('x-ratelimit-')}
    except urllib.error.HTTPError as e:
        # Read only structured diagnostic fields; never persist the raw error body.
        try:
            error=json.loads(e.read(65536)).get('error',{})
            detail={k:str(error.get(k,''))[:1000].replace(key,'[REDACTED]') for k in ('type','code','message')}
        except (ValueError,AttributeError,UnicodeError): detail={}
        headers={k:v for k,v in e.headers.items() if k.lower()=='retry-after' or k.lower().startswith('x-ratelimit-')}
        raise RuntimeError(f'Decisions HTTP {e.code}; '+json.dumps(dict(error=detail,rate_limit_headers=headers)).replace(key,'[REDACTED]')) from None
    except (urllib.error.URLError,TimeoutError,OSError):
        raise RuntimeError('Decisions connection failed or timed out; details suppressed to protect credentials.') from None
    elapsed=time.perf_counter()-start
    if len(raw)>4*1024*1024: raise RuntimeError('Oversized API response')
    # Do not persist a server accidentally echoing authorization.
    if key.encode() in raw: raise RuntimeError('API response contained credential material; discarded')
    try: result=json.loads(raw)
    except (ValueError,UnicodeError): raise RuntimeError('API response was not valid JSON') from None
    result['_http_rate_limit_headers']=rate_headers
    return result,elapsed


def validate_response(r,qs):
    if r.get('model')!=MODEL: raise ValueError('Unexpected response model')
    answers=r.get('answers',[])
    if len(answers)!=len(qs) or [x.get('name') for x in answers]!=[q['name'] for q in qs]: raise ValueError('Answer names/order mismatch')
    def number(v,lo,hi):
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi: raise ValueError('Invalid probability/score')
    for a,q in zip(answers,qs):
        if a.get('type')=='refusal': continue
        if a.get('type')!=q['type']: raise ValueError('Answer type mismatch')
        if q['type']=='predicate': number(a.get('probability'),0,1)
        else:
            number(a.get('confidence'),0,1)
            probs=a.get('probabilities',[])
            expected=[x['value'] for x in q['choices']] if q['type']=='choice' else list(range(len(q['levels'])))
            if len(probs)!=len(expected) or set(x['value'] for x in probs)!=set(expected): raise ValueError('Invalid probability options')
            for x in probs: number(x['probability'],0,1)
            if abs(sum(x['probability'] for x in probs)-1)>.02: raise ValueError('Probabilities do not sum to one')
            if q['type']=='choice' and a.get('choice') not in expected: raise ValueError('Unknown choice')
            if q['type']=='score':
                number(a.get('score'),0,len(expected)-1)
                if abs(a['score']-sum(x['value']*x['probability'] for x in probs))>.02: raise ValueError('Score differs from weighted indices')
    usage=r.get('usage',{})
    for k in ('input_tokens','output_tokens','total_tokens'):
        if type(usage.get(k)) is not int or usage[k]<0: raise ValueError('Missing/invalid token accounting')
    return answers
