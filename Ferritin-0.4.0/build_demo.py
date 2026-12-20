"""Regenerate distributable snapshots from the three development PDFs only."""
import json
from pathlib import Path
import jsonschema
from logic import AVAILABLE,CORPUS,make_project,process,validate,edit,linked
from exporter import render_docx,render_txt

def main():
    base=Path(__file__).resolve().parent
    out=base/'examples'
    out.mkdir(exist_ok=True)
    schema=json.loads((base/'schema.json').read_text('utf-8'))
    def save(d,stem):
        jsonschema.Draft202012Validator(schema).validate(validate(d))
        (out/(stem+'.json')).write_text(json.dumps(d,ensure_ascii=False,indent=2),'utf-8')
    d=make_project()
    for fn in AVAILABLE:
        process(d,(CORPUS/fn).read_bytes(),fn)
    save(d,'automatic')
    r=next(r for r in d['recommendations'] if linked(d,r)[0]['action']=='Подробный сбор анамнеза')
    edit(d,dict(id=r['id'],statement='Авторы рекомендуют подробно собрать анамнез у пациента с ЖДА, чтобы выявить возможные причины анемии.',
                comment='Учебная правка. Цель сбора анамнеза уточнена по пункту 6 руководства BSG. Требуется проверка экспертом.',
                criterion='Собран подробный анамнез для выявления возможных причин ЖДА.',criterion_status='pending'))
    save(d,'project')
    (out/'draft.docx').write_bytes(render_docx(d))
    (out/'draft.txt').write_text(render_txt(d),'utf-8')
    print(len(d['documents']),len(d['evidence_cards']),len(d['recommendations']),d['processing_report'])
if __name__=='__main__':main()
