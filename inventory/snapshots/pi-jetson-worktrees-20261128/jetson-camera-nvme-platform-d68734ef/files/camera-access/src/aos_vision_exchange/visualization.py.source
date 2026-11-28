# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""OEM-only pixel projection of an already accepted exact native result pair.

No inference, ground-truth labels, source selection, credentials or control.
The applications keep their existing strict v1 messages and resource rights.
"""
import math
from vision_common import protocol as p


def inverse(matrix):
    rows=[list(map(float,row))+[float(i==j) for j in range(3)] for i,row in enumerate(matrix)]
    for i in range(3):
        pivot=max(range(i,3),key=lambda j:abs(rows[j][i]));p.require(abs(rows[pivot][i])>1e-12,'DISPLAY_PROJECTION_SINGULAR')
        rows[i],rows[pivot]=rows[pivot],rows[i];scale=rows[i][i];rows[i]=[v/scale for v in rows[i]]
        for j in range(3):
            if j!=i:
                scale=rows[j][i];rows[j]=[a-scale*b for a,b in zip(rows[j],rows[i])]
    return [row[3:] for row in rows]


def empty():return dict(pathValid=False,path=[],detectionsValid=False,detections=[])


def validate(value):
    p.fields(value,('pathValid','path','detectionsValid','detections'));pv=p.boolean(value['pathValid']);dv=p.boolean(value['detectionsValid'])
    p.require(type(value['path']) is list and len(value['path'])<=64,'DISPLAY_PATH_LIMIT')
    p.require(bool(value['path'])==pv,'DISPLAY_PATH_VALIDITY')
    for point in value['path']:
        p.vector(point,2);p.number(point[0],0,1280);p.number(point[1],0,720)
    p.require(type(value['detections']) is list and len(value['detections'])<=128 and (dv or not value['detections']),'DISPLAY_DETECTION_LIMIT')
    for detection in value['detections']:
        p.fields(detection,('box','score','classId'));b=p.vector(detection['box'],4)
        p.number(b[0],0,1280);p.number(b[2],0,1280);p.number(b[1],0,720);p.number(b[3],0,720)
        p.require(b[0]<b[2] and b[1]<b[3],'DISPLAY_BOX_INVALID');p.number(detection['score'],0,1);p.integer(detection['classId'],0,3)
    return value


def project(raw,assessment,context):
    p.perception(raw);p.assessment(assessment);p.context(context)
    p.require(raw['binding']==assessment['binding']==context['binding'] and raw['frames']==assessment['frames']
        and raw['frames'][-1]==context['frame'],'DISPLAY_CAPTURE_MISMATCH')
    p.require(assessment['input']==dict(raw['producer'],modelProfile=raw['modelProfile'],preprocessingProfile=raw['preprocessingProfile']),
        'DISPLAY_PRODUCER_MISMATCH')
    return project_assessment(assessment,context,project_detections(raw['models']['autospeed']))


def project_detections(autospeed):
    """Keep only the bounded display projection from a validated raw result."""
    result=dict(detectionsValid=autospeed['valid'],detections=[])
    if autospeed['valid']:
        for row in autospeed['detections']:
            a,b,c,d=row['box'];box=[max(0.,min(1280.,a*1.25)),max(0.,min(720.,b*1.25+80)),
                max(0.,min(1280.,c*1.25)),max(0.,min(720.,d*1.25+80))]
            if box[0]<box[2] and box[1]<box[3]:result['detections'].append(dict(box=box,score=row['score'],classId=row['classId']))
    return result


def project_assessment(assessment,context,detections):
    """Complete the display projection with the matching interpreted result."""
    p.assessment(assessment);p.context(context)
    p.require(assessment['binding']==context['binding'] and assessment['frames'][-1]==context['frame'],
        'DISPLAY_CAPTURE_MISMATCH')
    result=empty()
    if assessment['state']!='AVAILABLE' or not context['calibration']['available']:return result
    if assessment['path']['valid']:
        mapping=inverse(context['calibration']['resizedToVehicle'])
        for point in assessment['path']['points']:
            value=[sum(a*b for a,b in zip(row,[*point,1.])) for row in mapping]
            if not all(math.isfinite(v) for v in value) or abs(value[2])<=1e-9:continue
            x=value[0]/value[2]*1.25;y=value[1]/value[2]*1.25+80
            if math.isfinite(x) and math.isfinite(y) and 0<=x<=1280 and 0<=y<=720:result['path'].append([x,y])
        result['pathValid']=bool(result['path'])
    result.update(detections)
    return validate(result)


def envelope(assessment,visualization):
    p.assessment(assessment);validate(visualization)
    value=dict(schemaVersion=2,kind='assessment-display',assessment=assessment,visualization=visualization)
    p.dumps(value,p.MAX_RESULT);return value
