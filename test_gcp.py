import asyncio
import os
from google.cloud import mediatranslation_v1beta1 as mediatranslation

async def test_stream():
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "FluentBridge-feedbacksnap-4bac1efe1691.json"
    client = mediatranslation.SpeechTranslationServiceAsyncClient()
    
    audio_config = mediatranslation.TranslateSpeechConfig(
        audio_encoding="linear16",
        source_language_code="es-ES",
        target_language_code="en-US",
        sample_rate_hertz=16000,
    )
    streaming_config = mediatranslation.StreamingTranslateSpeechConfig(
        audio_config=audio_config, 
        single_utterance=False
    )
    initial_request = mediatranslation.StreamingTranslateSpeechRequest(
        streaming_config=streaming_config
    )

    async def request_generator():
        print("Generator: Yielding initial request")
        yield initial_request
        print("Generator: Initial request yielded")
        await asyncio.sleep(1)
        print("Generator: Closing")

    print("Calling streaming_translate_speech...")
    try:
        # Probamos CON await
        res = client.streaming_translate_speech(request_generator())
        print(f"Result type before await: {type(res)}")
        
        responses = await res
        print(f"Responses object type: {type(responses)}")
        
        async for response in responses:
            print(f"Response received: {response}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    asyncio.run(test_stream())
