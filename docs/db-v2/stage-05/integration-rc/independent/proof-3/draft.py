def check(b,imp,o,put,read,sample,uuid4):
    def draft(key,doc):
        card=sample(key)
        card['admission'][0]['source'].update(id=doc,url='https://example.test/typo')
        receipt=imp.stage(o,uuid4(),b.bind([card]))
        assert not receipt['issue']
        return card
    card=draft('m','source-m')
    card['admission'][0]['source']['url']='https://example.test/correct'
    put('draft url corrected',[card])
    card=draft('n','source-n')
    card['admission'][0]['source']['sha256']='7'*64
    put('draft hash corrected',[card])
