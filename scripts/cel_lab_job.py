"""Phone lab. Character upload, R0 shrink, shared base, then cel candidates.
No file paths accepted from the phone, no external network calls or cache writes.
"""
import sys, json, contextlib, traceback, base64, hashlib, io
with contextlib.redirect_stdout(sys.stderr):
    from cel_lab_inputs import u, unpack, np, Image
    from cel_finish import calculate

def process(o):
    raw = base64.b64decode(o['image'].split(',')[-1], validate=True)
    options = dict(image=u.encode(raw))
    if 'point' in o:
        pt = [float(t) for t in o['point']]
        if len(pt) != 2 or not all(0 <= a <= 1 for a in pt):
            raise ValueError('두 좌표를 확인하세요.')
        options['point'] = pt
    result = u.process(options)
    a = unpack(result)
    w, h = result['w'], result['h']
    assert w <= 480 and h <= 640
    d = calculate(a)
    p, alpha = d['p'], a['alpha']
    assert len(p) <= 16 and not (p % 17).any()
    rgba = np.dstack((p[d['F']], alpha))
    def png(pixels):
        stream = io.BytesIO()
        Image.fromarray(pixels).save(stream, format='PNG')
        return 'data:image/png;base64,' + u.encode(stream.getvalue())
    scene = dict(w=w, h=h, sha=hashlib.sha256(raw).hexdigest(),
                 hash=hashlib.sha256(rgba.tobytes()).hexdigest(), inks=p.tolist(),
                 names=[rule[0] for rule in result['zones']['rules']],
                 base=u.encode(d['F'].tobytes()), alpha=u.encode(alpha.tobytes()),
                 zones=result['zones']['ids'], face=u.encode(d['face'].astype('uint8').tobytes()),
                 guard=d['method'])
    return dict(scene=scene, original=result['src'], prior=result['layers'][0],
                lit=png(np.dstack((p[d['H']], alpha))), band=u.encode(d['band'].tobytes()))

if __name__ == '__main__':
    try:
        with contextlib.redirect_stdout(sys.stderr):
            reply = process(json.load(sys.stdin))
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        reply = {'error':str(exc)[:160] or '이 원화를 처리할 수 없습니다.'}
    print(json.dumps(reply))
