import numpy as np
import random

height = 720
width =1280

num_events = 1000
time = 1*1e6
timestamps = np.random.randint(0, time, num_events)
timestamps_sorted = np.sort(timestamps)
noise_x = [ random.randint(0, width) for _ in range(num_events)]
noise_y = [ random.randint(0, height) for _ in range(num_events)]


with open('test_100.txt','w') as d:
   for i in range(num_events):
        t = timestamps_sorted[i]
        p = np.random.randint(0,2)
        if i!=num_events-1:
            d.write(str(noise_x[i])+','+str(noise_y[i])+','+str(p)+','+str(t)+'\n')
        else:
            d.write(str(noise_x[i])+','+str(noise_y[i])+','+str(p)+','+str(t))