"""Static common project/control tools; importing this never imports an engine."""
import json

from .hoard_link.proposals_element import PROPOSAL_TOOLS_JSON


def entry(name, description, properties=None, required=(), *, read=False, draft=True):
    return {'name': name, 'description': description + '\nKeywords: audiovisual, project, timeline, proyecto, montaje',
        'inputSchema': {'type': 'object', 'properties': properties or {}, 'required': list(required)},
        'annotations': {'readOnlyHint': read, 'destructiveHint': False, 'draftSafeHint': not read and draft, 'openWorldHint': False}}


TOOLS = [
    entry('audiovisual_objects', 'List native projects, scenes and timelines in enabled modules without enabling others / ver escenas y cortes nativos.', read=True),
    entry('studio_modules', 'List module state without starting engines / ver módulos sin arrancar motores.', read=True),
    entry('studio_module_set', 'Explicitly enable/stop one audiovisual module / activar o apagar un módulo.',
          {'module': {'type':'string','enum':['generation','editing']}, 'enabled':{'type':'boolean'},
           'automatic':{'type':'boolean','default':False}}, ['module','enabled'], draft=False),
    entry('audiovisual_projects', 'Read persistent audiovisual projects and revisions while modules are OFF / leer proyectos y revisiones.',
          {'project':{'type':'string'}}, read=True),
    entry('studio_project_create', 'Create an audiovisual project draft / crear proyecto audiovisual.',
          {'title':{'type':'string','minLength':1,'maxLength':200}}, ['title']),
    entry('studio_project_transfer', 'Bring a generated cut into the complete native editor, retaining original scenes, files and revisions / llevar corte al montaje.',
          {'project':{'type':'string'},'timeline_id':{'type':'string'},'production':{'type':'string'}}, ['project','timeline_id']),
    entry('video_export', 'Get the finished MP4 of any video of the studio, rendering it when it has none / sacar el vídeo terminado.\n'
          'Works the same for a production and for a montage. Answers state, job and, when done, path; ask again with only `job` until '
          'state is done.\nKeywords: export, render, mp4, exportar, vídeo final',
          {'production':{'type':'string','description':'A production slug or a montage id (prj_...).'},
           'job':{'type':'string','description':'The job of a render already started.'},
           'aspect':{'type':'string','description':'Which cut, when the production has several (16:9, 9:16...).'},
           'preset':{'type':'string','description':'Export preset of a montage (default final).'}}),
    entry('video_from_thing', 'Make a video from anything of another app: a presentation, an article, a recording, pictures, a table / hacer un vídeo con algo de otra app.\n'
          'Every slide, sentence or picture becomes an editable shot with its caption. The video remembers its source: when that changes, '
          'video_update puts the difference on the timeline. Seconds, no model.\nKeywords: slides to video, article to video, audiogram, presentación a vídeo',
          {'uri':{'type':'string','description':'hoard:// address of the thing (hub_things finds them).'},
           'title':{'type':'string'},'shape':{'type':'string','enum':['16:9','9:16','1:1'],'description':'Left out: that of its pictures.'}}, ['uri']),
    entry('video_update', 'Bring into a video what changed in the thing it was made from, as changes the person keeps or discards / poner un vídeo al día con su origen.\n'
          'Only what changed in the source; cuts and texts made by hand stay.\nKeywords: update, sync, source changed, actualizar',
          {'production':{'type':'string','description':'A montage id (prj_...).'}}, ['production']),
    entry('video_sources', 'List the videos made from another thing and which are behind it / ver qué vídeos se han quedado atrás.\nKeywords: outdated, stale, origen',
          {}, read=True),
    entry('clip_from_image', 'Turn a picture file into a moving clip in one call / convertir una imagen en un clip.\n'
          'Imports it into a project (a new one unless given) and animates it. Follow the job with studio_job.\nKeywords: animate, image to video, animar',
          {'path':{'type':'string'},'title':{'type':'string'},'project':{'type':'string'},
           'prompt':{'type':'string','description':'What moves: the subject and the camera.'},
           'seconds':{'type':'number'},'engine':{'type':'string'}}, ['path']),
]
NAMES = {item['name'] for item in TOOLS}
# The tools every app of the family has for changes a person keeps or discards one by one.
PROPOSALS = [{'name': name, 'description': tool['description'].replace('{kinds}', 'hoard://prospero/production/<id>')
              + '\nKeywords: propose, review, keep, discard, propuesta, conservar, descartar',
              'inputSchema': tool['inputSchema'], 'x-common': 'proposals',
              'annotations': {'readOnlyHint': tool['readOnly'], 'destructiveHint': False, 'idempotentHint': tool['readOnly'], 'openWorldHint': False}}
             for name, tool in json.loads(PROPOSAL_TOOLS_JSON).items()]
