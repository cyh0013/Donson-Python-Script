import datetime
import logging
import os

from obs import DeleteObjectsRequest, Object, ObsClient, AppendObjectContent, PutObjectHeader

from dowl.common_utils.fs_util import os_mkdir
from dowl.connector._registry import register_connector_class


def callback(transferredAmount, totalAmount, totalSeconds):
    # 获取下载平均速率(KB/S)
    # logging.info(f"下载平均速率{transferredAmount * 1.0 / totalSeconds / 1024 / 1024}MB/S")
    # 获取下载进度百分比
    logging.info(f"下载进度百分比{transferredAmount * 100.0 / totalAmount}")


@register_connector_class('obs')
class OBSBucketConnector(object):
    def __init__(self, access_key_id, access_key_secret, region, **kwargs):
        self.access_key_id = access_key_id
        self.access_key_secret = access_key_secret
        self.endpoint = f'https://obs.{region}.myhuaweicloud.com'

        if not all((self.access_key_id, self.access_key_secret, region)):
            logging.error('access_key_id or access_key_secret or region is missing, fallback to ')

        self.obs = ObsClient(
            access_key_id=self.access_key_id,
            secret_access_key=self.access_key_secret,
            server=self.endpoint
        )

    def create_bucket(self, bucket_name, header=None, location=None, extensionHeaders=None):
        return self.obs.createBucket(bucketName=bucket_name, header=header, location=location,
                                     extensionHeaders=extensionHeaders)

    def has_bucket(self, bucket_name, extensionHeaders=None):
        exists = True
        resp = self.obs.headBucket(bucketName=bucket_name, extensionHeaders=extensionHeaders)
        if resp.status == 404:
            exists = False
        return exists

    def get_bucket(self, bucket_name):
        """
        获取桶信息
        :param bucket_name: 桶名
        :return: 桶信息list
        """
        bucket_list = []
        if self.has_bucket(bucket_name):
            bucket_list = self.obs.listBuckets(bucket_name)
        return bucket_list

    def mkdir(self, bucket_name, obs_path):
        exists = True
        if obs_path.endswith('/'):
            new_path = obs_path
        else:
            new_path = f"{obs_path}/"
        resp = self.obs.putContent(bucket_name, new_path, "")
        if resp.status >= 300:
            logging.error('errorCode:', resp.errorCode)
            logging.error('errorMessage:', resp.errorMessage)
            exists = False
        return exists

    def is_null_dir(self, bucket_name, obs_path):
        is_null_dir = False
        object_list = self.obs.listObjects(bucket_name, obs_path, encoding_type="url")
        if object_list.get("status") == 200:
            content_list = object_list.get("body").get("contents")
            if len(content_list) == 1:
                is_null_dir = True
        else:
            logging.error(f'errorCode:查询错误!!{object_list.get("status")}')
        return is_null_dir

    def is_exists(self, bucket_name, obs_path):
        """
        判断文件夹是否存在
        :param bucket_name: obs桶名
        :param obs_path:    obs路径
        :return: 是否存在
        """
        is_exists = False
        object_list = self.obs.listObjects(bucket_name, obs_path, encoding_type="url")
        if object_list.get("status") == 200:
            content_list = object_list.get("body").get("contents")
            if len(content_list) > 0:
                is_exists = True
        else:
            logging.error('is_exists():errorCode:查询错误!!')
        return is_exists

    def delete_null_dir(self, bucket_name, obs_path):
        is_delete = False
        if not self.is_exists(bucket_name, obs_path):
            logging.warning('is_delete():文件夹不存在！！')
            return is_delete
        is_null_dir = self.is_null_dir(bucket_name, obs_path)
        if is_null_dir:
            self.obs.deleteObject(bucket_name, obs_path)
            is_delete = True
        else:
            logging.error("delete_null_dir():目录不是空目录！！")
        return is_delete

    def recursive_delete_file(self, bucket_name, obs_path):
        is_success = False
        page = 1
        failed_list = []
        total_delete_num = 0
        if not self.is_exists(bucket_name, obs_path):
            logging.warning('is_delete():文件夹不存在！！')
            return is_success
        object_list = self.obs.listObjects(bucket_name, obs_path, encoding_type="url")
        while True:
            logging.info("Start to delete page %s" % page)
            page += 1
            need_to_delete_objects = [Object(key=i["key"], versionId=None) for i in object_list.body["contents"]]
            need_to_delete_objects.sort(key=lambda x: len(x.key), reverse=True)
            resp = self.obs.deleteObjects(bucket_name,
                                          DeleteObjectsRequest(False, need_to_delete_objects, encoding_type="url"))
            for delete in resp.body.deleted:
                logging.info("Successfully deleted %s " % delete.key)
                total_delete_num += 1
            if resp.body.error:
                for err in resp.body.error:
                    logging.warning("Failed to delete %s" % err.key)
                    failed_list.append(err.key)
            if not object_list.body["is_truncated"]:
                break
            object_list = self.obs.listObjects(bucket_name, prefix=obs_path,
                                               encoding_type="url", marker=object_list.body["next_marker"])
        logging.info("Total deleted %s objects" % total_delete_num)
        if len(failed_list) == 1 or len(failed_list) == 0:
            is_success = True
        else:
            for i in failed_list:
                logging.warning("Failed to delete %s, please try again" % i)
        return is_success

    def download_file(self, bucket_name, obs_path, local_path="download"):
        """
        遍历下载文件
        :param bucket_name: obs桶名
        :param obs_path:    obs路径
        :param local_path:  本地路径
        :return: 是否成功&本地文件路径
        """
        is_success = False
        page = 1
        local_file_list = []
        now_time = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
        if not self.is_exists(bucket_name, obs_path):
            logging.warning(f'{obs_path}:文件夹不存在！！')
            return is_success
        os_mkdir(local_path)
        object_list = self.obs.listObjects(bucket_name, obs_path, encoding_type="url")
        while True:
            logging.info("Start to download page %s" % page)
            page += 1
            if object_list.get("status") == 200:
                content_list = object_list.get("body").get("contents")
                for i in content_list:
                    object_key = i.get("key")
                    obs_file_name = object_key.split("/")[-1]
                    resp = self.obs.getObject(bucketName=bucket_name, objectKey=object_key)
                    local_file = os.path.join(local_path, now_time + "_" + obs_file_name)
                    if resp.body.contentLength == 0:
                        logging.warning(f'{object_key} download_file():文件大小为0')
                        continue
                    if resp.status < 300:
                        logging.info('Get Object Succeeded')
                        logging.info('requestId:', resp.requestId)
                        # 读取对象内容
                        with open(local_file, 'wb') as f:
                            while True:
                                chunk = resp.body.response.read(65536)
                                if not chunk:
                                    break
                                f.write(chunk)
                        resp.body.response.close()
                        logging.info('object has been downloaded to ' + local_file)
                        local_file_list.append(local_file)
                    else:
                        logging.error('Get Object Failed')
                    logging.error(f'requestId:{resp.requestId}')
                    logging.error(f'errorCode:{resp.errorCode}')
                    logging.error(f'errorMessage:{resp.errorMessage}')
                is_success = True
            else:
                is_success = False
                logging.error(f'download_file():errorCode:查询错误!! {object_list}')
                break
            object_list = self.obs.listObjects(bucket_name, prefix=obs_path, encoding_type="url",
                                               marker=object_list.body["next_marker"])
        logging.info("Total download %s objects" % len(local_file_list))
        return is_success, local_file_list

    def download_files(self, bucket_name, prefix_obs_path, local_path="download"):
        """
        批量下载
        :param bucket_name: obs桶名
        :param prefix_obs_path:  obs路径
        :param local_path: 本地路径
        :return:是否成功
        """
        is_success = False
        if not self.is_exists(bucket_name, prefix_obs_path):
            logging.warning(f'obs:{prefix_obs_path}文件夹不存在！！')
            return is_success
        else:
            try:
                os_mkdir(local_path)
                logging.info(f"Start to download {prefix_obs_path} files")
                resp = self.obs.downloadFiles(bucketName=bucket_name, prefix=prefix_obs_path, downloadFolder=local_path)
                if resp.failed_tasks == 0 and resp.successful_tasks == resp.total_tasks:
                    is_success = True
                else:
                    logging.error('批量下载文件失败！总任务数：{}，成功任务数：{}，失败任务数：{}'.format(resp.total_tasks,
                                                                                                    resp.successful_tasks,
                                                                                                    resp.failed_tasks))
            except:
                import traceback
                logging.error(traceback.format_exc())
        return is_success, local_path

    def upload_file(self, bucket_name, obs_path, local_path):
        """
        上传文件
        :param bucket_name: obs桶名
        :param obs_path:    obs路径
        :param local_path:  本地路径
        :return: 是否成功
        """
        is_success = False
        if not os.path.exists(local_path):
            logging.warning(f'{local_path}:文件不存在！！')
            return is_success
        logging.info(f"Start to upload local:{local_path} files to obs:{obs_path}")
        resp = self.obs.putFile(bucketName=bucket_name, objectKey=obs_path, file_path=local_path)
        if resp.status < 300:
            logging.info('Upload File Succeeded')
            logging.info(f'requestId:{resp.requestId}')
            is_success = True
        else:
            logging.error('Upload File Failed')
            logging.error(f'requestId:{resp.requestId}')
            logging.error(f'errorCode:{resp.errorCode}')
            logging.error(f'errorMessage:{resp.errorMessage}')
        return is_success

    def upload_breakpoint_resume_file(self, bucket_name, obs_path, local_path, part_size=10 * 1024 * 1024, task_num=5):
        """
        断点续传上传文件
        :param bucket_name: obs桶名
        :param obs_path:    obs路径
        :param local_path:  本地文件路径
        :param part_size:   分片大小，默认10MB
        :param task_num:    并发任务数，默认5
        :return: 是否成功
        """
        is_success = False
        if not os.path.exists(local_path):
            logging.warning(f'{local_path}:文件不存在！！')
            return is_success

        # 检查父目录是否存在（而不是目标文件）
        obs_dir = '/'.join(obs_path.split('/')[:-1]) if '/' in obs_path else ''
        if obs_dir and not self.is_exists(bucket_name, obs_dir):
            logging.warning(f'{obs_dir}:目录不存在，尝试创建...')
            self.mkdir(bucket_name, obs_dir)

        try:
            resp = self.obs.uploadFile(bucketName=bucket_name, objectKey=obs_path, uploadFile=local_path,
                                       partSize=part_size,
                                       taskNum=task_num, enableCheckpoint=True)
            if resp.status < 300:
                logging.info('Upload File Succeeded')
                logging.info(f'requestId:{resp.requestId}')
                is_success = True
            else:
                logging.error('Upload File Failed')
                logging.error(f'requestId:{resp.requestId}')
                logging.error(f'errorCode:{resp.errorCode}')
                logging.error(f'errorMessage:{resp.errorMessage}')
        except:
            import traceback
            logging.error('Upload File Failed')
            logging.error(traceback.format_exc())
        return is_success

    def upload_content_to_obs_file(self, bucket_name, obs_file_path, content):
        """
        上传内容
        :param bucket_name: obs桶名
        :param obs_file_path: obs文件路径
        :param content:     内容
        :return: 是否成功
        """
        is_success = False
        if not self.is_exists(bucket_name, obs_file_path):
            logging.warning(f'{obs_file_path}:文件不存在！！')
            return is_success

        resp = self.obs.putContent(bucketName=bucket_name, objectKey=obs_file_path, content=content)
        if resp.status < 300:
            logging.info('Upload Content Succeeded')
            logging.info(f'requestId:{resp.requestId}')
            is_success = True
        else:
            logging.error('Upload Content Failed')
            logging.error(f'requestId:{resp.requestId}')
            logging.error(f'errorCode:{resp.errorCode}')
            logging.error(f'errorMessage:{resp.errorMessage}')
        return is_success

    def upload_append_content_to_obs_file(self, bucket_name, obs_file_path, content):
        """
        追加上传内容
        :param bucket_name: obs桶名
        :param obs_file_path: obs文件路径
        :param content:     内容
        :return: 是否成功
        """
        is_success = False
        if not self.is_exists(bucket_name, obs_file_path):
            logging.warning(f'{obs_file_path}:文件不存在！！')
            return is_success

        object_content = AppendObjectContent()
        object_content.content = content
        object_content.position = 0
        try:
            resp = self.obs.appendObject(bucketName=bucket_name, objectKey=obs_file_path, content=object_content)
            if resp.status < 300:
                logging.info('Append Object Succeeded')
                logging.info(f'requestId:{resp.requestId}')
                logging.info(f'nextPosition:{resp.body.nextPosition}')
                is_success = True
            else:
                logging.error('Append Object Failed')
                logging.error(f'requestId:{resp.requestId}')
                logging.error(f'errorCode:{resp.errorCode}')
                logging.error(f'errorMessage:{resp.errorMessage}')
        except:
            import traceback
            logging.error('Append Object Failed')
            logging.error(traceback.format_exc())
        return is_success
