# coding: utf-8

import os
from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkmetastudio.v1.region.metastudio_region import MetaStudioRegion
from huaweicloudsdkcore.exceptions import exceptions
from huaweicloudsdkmetastudio.v1 import *

if __name__ == "__main__":
    # The AK and SK used for authentication are hard-coded or stored in plaintext, which has great security risks. It is recommended that the AK and SK be stored in ciphertext in configuration files or environment variables and decrypted during use to ensure security.
    # In this example, AK and SK are stored in environment variables for authentication. Before running this example, set environment variables CLOUD_SDK_AK and CLOUD_SDK_SK in the local environment
    # ak = os.environ["CLOUD_SDK_AK"]
    # sk = os.environ["CLOUD_SDK_SK"]
    ak = "SFDDLWTCP3BEQUP0JPIK"
    sk = "HGqOMwVce3sa0U0fjidtuKLPeKinxzfLFSuBUvYh"
    projectId = "{project_id}"

    credentials = BasicCredentials(ak, sk, projectId)

    client = MetaStudioClient.new_builder() \
        .with_credentials(credentials) \
        .with_region(MetaStudioRegion.value_of("<YOUR REGION>")) \
        .build()

    try:
        request = Create2dModelTrainingJobRequest()
        request.body = Create2dModelTrainingJobReq(
            is_background_replacement=True,
            video_multipart_count=2,
            contact="1**********",
            name="测试角色"
        )
        response = client.create2d_model_training_job(request)
        print(response)
    except exceptions.ClientRequestException as e:
        print(e.status_code)
        print(e.request_id)
        print(e.error_code)
        print(e.error_msg)