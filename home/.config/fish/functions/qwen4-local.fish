function qwen4-local
    set -l backend --device none -ngl 0
    
    if test "$argv[1]" = gpu
        set backend --device Vulkan0 -ngl 8
    end
    
    llama-server \
                -m "$HOME/models/qwen4/UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf" \
                --load-mode mmap \
                --lazy-mode on \
                -ot per_layer_token_embd=CPU \
                -c 8192 \
                -np 1 \
                -a qwen4 \
                --reasoning off \
                --host 127.0.0.1 \
                --port 8080 \
                $backend
end
