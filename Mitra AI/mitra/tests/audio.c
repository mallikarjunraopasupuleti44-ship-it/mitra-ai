#include "../core/Bridge.h"
#include <stdio.h>
static float audio[16*16000];
int main(int argc,char **argv) {
    char text[4096]={0},lang[16];
    float score;
    if(argc!=4)return 2;
    int count=fread(audio+4000,sizeof(float),14*16000,stdin);
    int n=transcribe(argv[1],audio,count+16000,argv[2],argv[3],text,sizeof(text),&score,lang,NULL);
    unload_speech();
    if(n<=0)return 1;
    printf("%s %.3f %s\n",lang,score,text);
}
