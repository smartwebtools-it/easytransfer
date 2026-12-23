import boto3, json, os, re, time, uuid
from datetime import datetime, timedelta, timezone
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from botocore.config import Config
TABLE=os.environ['TABLE_NAME']; BUCKET=os.environ['BUCKET_NAME']; SROLE=os.environ['SCHEDULER_ROLE_ARN']
ddb=boto3.resource('dynamodb').Table(TABLE); s3=boto3.client('s3',region_name=os.environ.get('AWS_REGION','eu-south-1'),endpoint_url='https://s3.eu-south-1.amazonaws.com',config=Config(signature_version='s3v4',request_checksum_calculation='when_required',response_checksum_validation='when_required')); sched=boto3.client('scheduler')
def resp(code,body=None): return {'statusCode':code,'body':json.dumps(body or {})}
def send(domain,stage,cid,payload):
    try:
        boto3.client('apigatewaymanagementapi',endpoint_url=f'https://{domain}/{stage}').post_to_connection(ConnectionId=cid,Data=json.dumps(payload).encode())
        return True
    except Exception:
        try: ddb.delete_item(Key={'connectionId':cid})
        except Exception: pass
        return False
def peers(room):
    if not room: return []
    return ddb.query(IndexName='roomId-index',KeyConditionExpression=Key('roomId').eq(room)).get('Items',[])
def notify(domain,stage,room,exclude,payload):
    for p in peers(room):
        if p['connectionId']!=exclude: send(domain,stage,p['connectionId'],payload)
def schedule_delete(key,fn_arn,secs=180):
    when=datetime.now(timezone.utc)+timedelta(seconds=secs)
    sched.create_schedule(Name='easytransfer-delete-'+uuid.uuid4().hex[:20],ScheduleExpression='at('+when.strftime('%Y-%m-%dT%H:%M:%S')+')',ScheduleExpressionTimezone='UTC',FlexibleTimeWindow={'Mode':'OFF'},ActionAfterCompletion='DELETE',Target={'Arn':fn_arn,'RoleArn':SROLE,'Input':json.dumps({'easytransfer_cleanup':True,'key':key})})
def handler(event,context):
    if event.get('easytransfer_cleanup'):
        key=event.get('key','')
        if key.startswith('temp/'): s3.delete_object(Bucket=BUCKET,Key=key)
        return {'deleted':key}
    rc=event.get('requestContext',{}); route=rc.get('routeKey'); cid=rc.get('connectionId'); domain=rc.get('domainName'); stage=rc.get('stage')
    if route=='$connect':
        if {k.lower():v for k,v in (event.get('headers') or {}).items()}.get('origin')!='https://smartwebtools.dev': return resp(403)
        ddb.put_item(Item={'connectionId':cid,'connectedAt':int(time.time()),'expiresAt':int(time.time())+7500})
        return resp(200)
    if route=='$disconnect':
        item=ddb.get_item(Key={'connectionId':cid}).get('Item',{})
        ddb.delete_item(Key={'connectionId':cid})
        if item.get('roomId'): notify(domain,stage,item['roomId'],cid,{'type':'peer-left','roomId':item['roomId'],'from':cid})
        return resp(200)
    try: body=json.loads(event.get('body') or '{}')
    except Exception: return resp(400,{'error':'invalid json'})
    action=body.get('action') or body.get('type')
    if action=='ping':
        send(domain,stage,cid,{'type':'pong'}); return resp(200,{'type':'pong'})
    if action=='join':
        room=str(body.get('roomId') or '')[:128]
        if not room: return resp(400,{'error':'roomId required'})
        ddb.update_item(Key={'connectionId':cid},UpdateExpression='SET roomId=:r, expiresAt=:e',ExpressionAttributeValues={':r':room,':e':int(time.time())+7500})
        others=[p['connectionId'] for p in peers(room) if p['connectionId']!=cid]
        out={'type':'joined','roomId':room,'connectionId':cid,'peers':others,'peerCount':len(others)}
        send(domain,stage,cid,out); notify(domain,stage,room,cid,{'type':'peer-joined','roomId':room,'from':cid})
        return resp(200,out)
    if action in ('create-upload','get-upload-url'):
        name=re.sub(r'[^A-Za-z0-9._-]','_',str(body.get('fileName') or 'file'))[:120] or 'file'
        key=f'temp/{uuid.uuid4().hex}/{name}'
        size=int(body.get('size') or 0)
        if not 0<size<=105000000: return resp(400,{'error':'size'})
        upload=s3.generate_presigned_url('put_object',Params={'Bucket':BUCKET,'Key':key,'ContentLength':size},ExpiresIn=180)
        download=s3.generate_presigned_url('get_object',Params={'Bucket':BUCKET,'Key':key},ExpiresIn=180)
        schedule_delete(key,context.invoked_function_arn,900)
        out={'type':'upload-url','key':key,'uploadUrl':upload,'downloadUrl':download,'expiresIn':180}
        send(domain,stage,cid,out); return resp(200,out)
    if action in ('get-download-url','create-download'):
        key=str(body.get('key') or '')
        if not key.startswith('temp/'): return resp(400,{'error':'invalid key'})
        schedule_delete(key,context.invoked_function_arn)
        out={'type':'download-url','key':key,'downloadUrl':s3.generate_presigned_url('get_object',Params={'Bucket':BUCKET,'Key':key},ExpiresIn=180),'expiresIn':180}
        send(domain,stage,cid,out); return resp(200,out)
    # signaling WebRTC e messaggi generici: inoltra agli altri nella stanza
    item=ddb.get_item(Key={'connectionId':cid}).get('Item',{})
    room=str(body.get('roomId') or item.get('roomId') or '')
    if not room: return resp(400,{'error':'join a room first'})
    out=dict(body); out.setdefault('type',action or 'signal'); out['from']=cid; out['roomId']=room
    target=body.get('targetConnectionId') or body.get('to')
    if target: send(domain,stage,target,out)
    else: notify(domain,stage,room,cid,out)
    return resp(200,{'type':'forwarded','roomId':room})
